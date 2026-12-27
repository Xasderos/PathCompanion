import json
import tempfile
import unittest
from pathlib import Path

from pathcompanion.builds import BuildError, Library, default_folder, entry_summary, entry_title, field_text, file_stem, parse, same_build, set_field
from pathcompanion.db import open_database
from pathcompanion.settings import load_folder, save_folder

SAMPLE = {
    "name": "Asesina", "author": "Yo", "future_field": {"x": 1.5},
    "passives": ["attack_speed25", {"id": "melee2", "weapon_set": 1, "future": True}],
    "skills": [{"id": "Metadata/Items/Gems/SkillGemExplosiveGrenade", "level_interval": [1, 30],
                "support_skills": ["Metadata/Items/Gems/SupportGemFastForward"]}],
    "inventory_slots": [{"inventory_id": "Helm1", "additional_text": "<b>{<red>{Vida}}\nMás"}],
}


class BuildsTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.folder = self.root / "BuildPlanner"
        self.folder.mkdir()
        self.trashed = []
        self.library = Library(self.folder, self.trashed.append)
        self.source = self.root / "guia.build"
        self.source.write_text(json.dumps(SAMPLE), "utf-8")

    def names(self):
        return sorted(f.name for f in self.folder.iterdir())

    def test_only_the_documented_folder(self):
        for path in (self.root, self.root / "nada" / "BuildPlanner"):
            with self.assertRaises(BuildError):
                Library(path)

    def test_creates_only_the_last_folder(self):
        folder = self.root / "Path of Exile 2" / "BuildPlanner"
        with self.assertRaises(BuildError):
            Library(folder)
        folder.parent.mkdir()
        self.assertEqual(Library(folder).builds(), [])
        self.assertTrue(folder.is_dir())

    def test_default_folder_is_in_the_library_with_the_game(self):
        self.assertEqual(default_folder(self.root), "")
        (self.root / "steamapps").mkdir()
        libraries = self.root / "steamapps" / "libraryfolders.vdf"
        libraries.write_text('''"libraryfolders"
{
	"0" { "path"		"/uno"
		"apps" { "730"		"2694490" } }
	"1" { "path"		"/mnt/dos"
		"apps" { "2694490"		"154852134505" } }
}''')
        folder = default_folder(self.root)
        self.assertTrue(folder.startswith("/mnt/dos/") and folder.endswith("/My Games/Path of Exile 2/BuildPlanner"))
        libraries.write_text('"path" "/uno"')
        self.assertEqual(default_folder(self.root), "")

    def test_add_copies_the_exact_file_without_overwriting(self):
        path = self.library.add(self.source)
        self.assertEqual(path.read_bytes(), self.source.read_bytes())
        self.library.add(self.source)
        self.assertEqual(self.names(), ["guia (2).build", "guia.build"])
        with self.assertRaises(BuildError):
            self.library.add(path)
        self.source.write_text("{")
        with self.assertRaises(BuildError):
            self.library.add(self.source)
        self.assertEqual(len(self.names()), 2)

    def test_edit_keeps_unknown_fields_and_file_name(self):
        path = self.library.add(self.source)
        build = self.library.load(path)
        set_field(build.data, "author", "")
        set_field(build.data["passives"][0], "level_interval", "5-20")
        self.assertEqual(self.library.save(build), path)
        saved = json.loads(path.read_text("utf-8"))
        self.assertNotIn("author", saved)
        self.assertEqual(saved["future_field"], {"x": 1.5})
        self.assertEqual(saved["passives"], [{"id": "attack_speed25", "level_interval": [5, 20]},
                                             {"id": "melee2", "weapon_set": 1, "future": True}])
        self.assertEqual(self.names(), ["guia.build"])

    def test_save_never_overwrites_outside_changes(self):
        path = self.library.add(self.source)
        build = self.library.load(path)
        path.write_text(json.dumps(SAMPLE | {"author": "Otra persona"}), "utf-8")
        with self.assertRaises(BuildError):
            self.library.save(build)
        self.assertEqual(self.library.load(path).data["author"], "Otra persona")

    def test_rename_moves_the_file_and_avoids_conflicts(self):
        path = self.library.rename(self.library.add(self.source), "Jefes: 1/2")
        self.assertEqual((path.name, self.library.load(path).data["name"]), ("Jefes- 1-2.build", "Jefes: 1/2"))
        self.library.create("Otra")
        for name in ("otra", " ", "..."):
            with self.assertRaises(BuildError):
                self.library.rename(path, name)
        self.assertEqual(self.names(), ["Jefes- 1-2.build", "Otra.build"])
        path = self.library.rename(path, "JEFES: 1/2")  # solo mayúsculas
        self.assertEqual(self.names(), ["JEFES- 1-2.build", "Otra.build"])

    def test_duplicate_numbers_the_copies(self):
        path = self.library.add(self.source)
        self.library.duplicate(path)
        self.library.duplicate(path)
        self.assertEqual([b.data["name"] for b in self.library.builds()], ["Asesina", "Asesina (copy 2)", "Asesina (copy)"])
        self.assertEqual(self.names(), ["Asesina (copy 2).build", "Asesina (copy).build", "guia.build"])

    def test_add_data_never_overwrites(self):
        for name in ("Fase 1.build", "Fase 1 (2).build"):
            self.assertEqual(self.library.add_data({"name": "Fase 1"}).name, name)
        with self.assertRaises(BuildError):
            self.library.add_data({"name": ""})

    def test_replace_data_keeps_the_file_name_and_bins_the_old_one(self):
        path = self.library.add_data({"name": "Fase 1"})
        self.assertEqual(self.library.replace_data({"name": "fase 1", "author": "Yo"}), path)
        self.assertEqual((self.names(), self.trashed), (["Fase 1.build"], [path]))
        self.assertEqual(self.library.named("Fase 1").data["author"], "Yo")
        self.assertEqual(self.library.replace_data({"name": "Otra"}).name, "Otra.build")
        self.assertEqual(self.trashed, [path])

    def test_replace_data_changes_nothing_without_a_trash(self):
        def fail(_):
            raise BuildError("no")

        self.library.add_data({"name": "Fase 1"})
        with self.assertRaises(BuildError):
            Library(self.folder, fail).replace_data({"name": "Fase 1", "author": "Yo"})
        self.assertEqual(self.names(), ["Fase 1.build"])
        self.assertNotIn("author", self.library.named("Fase 1").data)

    def test_same_build(self):
        def build(ascendancy, *passives):
            return {"ascendancy": ascendancy, "passives": [{"id": str(p)} for p in passives]}

        old = build("A", *range(10))
        self.assertTrue(same_build(old, build("A", *range(1, 11))))
        self.assertFalse(same_build(old, build("A", *range(5, 15))))
        self.assertFalse(same_build(old, build("B", *range(10))))

    def test_delete_uses_the_trash_and_only_inside_the_folder(self):
        path = self.library.add(self.source)
        self.library.delete(path)
        self.assertEqual(self.trashed, [path])
        link = self.folder / "enlace.build"
        link.symlink_to(self.source)
        for other in (self.source, link, self.folder / "notas.txt"):
            with self.assertRaises(BuildError):
                self.library.delete(other)
        self.assertEqual([b.path for b in self.library.builds()], [path])

    def test_damaged_files_are_listed_with_their_problem(self):
        (self.folder / "rota.build").write_text("{")
        (self.folder / "notas.txt").write_text("no es mía")
        [build] = self.library.builds()
        self.assertIsNone(build.data)
        self.assertTrue(build.problem)

    def test_rejects_invalid_content(self):
        for raw in (b"[]", b"\xff", b"{}", b'{"name": ""}', b'{"name": "a", "x": NaN}', b'{"name": "a", "skills": {}}',
                    b'{"name": "a", "passives": [3]}', b'{"name": "a", "inventory_slots": ["Helm1"]}',
                    b'{"name": "a", "skills": [{"id": "b", "support_skills": 1}]}', b"[" * 200_000):
            with self.subTest(raw[:60]), self.assertRaises(BuildError):
                parse(raw)
        self.assertEqual(parse(b'\xef\xbb\xbf{"name": "a"}'), {"name": "a"})

    def test_official_example(self):
        # Extracto del ejemplo de https://www.pathofexile.com/developer/docs/game#buildplanner
        data = parse(rb"""{"name": "Titan Warrior", "author": "Grinding Gear Games", "ascendancy": "Warrior1",
            "passives": ["melee17", {"id": "strength17", "additional_text": "<m>{<red>{Strength +5 is recommended}}"}],
            "skills": [{"id": "Metadata/Items/Gems/SkillGemEarthquake", "additional_text": "Intended to be taken <green>{BEFORE} BoneShatter",
                        "support_skills": ["Metadata/Items/Gems/SupportGemFastForward", "Metadata/Items/Gem/SupportGemTireless"]}],
            "inventory_slots": [{"inventory_id": "Weapon1", "additional_text": "<silver>{Any Two Handed Mace}\n\n<grey>{Stat Priority}"}]}""")
        self.assertEqual(entry_summary(data["passives"][1]), "Strength +5 is recommended")
        self.assertEqual([entry_title(e) for e in data["skills"][0]["support_skills"]], ["Fast Forward", "Tireless"])
        self.assertEqual(entry_summary(data["inventory_slots"][0]), "Any Two Handed Mace")
        for entry in (*data["passives"], *data["skills"], *data["inventory_slots"]):
            set_field(entry, "additional_text", field_text(entry, "additional_text"))
            set_field(entry, "level_interval", "0-100")

    def test_null_optional_fields(self):
        data = parse(b'{"name": "a", "author": null, "passives": null, "skills": [{"id": "b", "support_skills": null}]}')
        self.assertEqual((data["skills"], field_text(data, "author")), ([{"id": "b"}], ""))
        self.assertNotIn("passives", data)

    def test_fields(self):
        entry = {"id": "x"}
        for key, text, value in (("level_interval", "7", 7), ("level_interval", "1 - 100", [1, 100]), ("weapon_set", "2", 2),
                                 ("slot_x", "0", 0), ("additional_text", "<red>{a}\n", "<red>{a}\n")):
            set_field(entry, key, text)
            self.assertEqual(entry[key], value)
        for key, text in (("level_interval", "30-1"), ("level_interval", "1-101"), ("level_interval", "a"),
                          ("weapon_set", "3"), ("slot_y", "-1"), ("additional_text", "}{")):
            with self.subTest(key), self.assertRaises(BuildError):
                set_field(entry, key, text)
        self.assertEqual(field_text(entry, "level_interval"), "1-100")
        set_field(entry, "level_interval", "")
        self.assertNotIn("level_interval", entry)

    def test_readable_names(self):
        data = parse(json.dumps(SAMPLE).encode())
        self.assertEqual(entry_title(data["skills"][0]), "Explosive Grenade")
        self.assertEqual(entry_summary(data["skills"][0]), "Level 1-30 · 1 support")
        self.assertEqual(entry_summary(data["inventory_slots"][0]), "Vida")
        self.assertEqual(file_stem("CON"), "CON_")
        self.assertLessEqual(len(file_stem("ñ" * 500).encode()), 180)

    def test_folder_setting_keeps_any_path(self):
        db = open_database(":memory:")
        self.addCleanup(db.close)
        self.assertEqual(load_folder(db), "")
        path = "/home/ñ (x)/" + "a" * 150 + "/BuildPlanner"
        save_folder(db, path)
        self.assertEqual(load_folder(db), path)
