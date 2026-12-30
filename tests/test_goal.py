import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from pathcompanion import equipment
from pathcompanion.builds import Build as File, BuildError, Library, parse
from pathcompanion.damage import compare, ignored, pool
from pathcompanion.db import open_database
from pathcompanion.goal import Plans, grouped
from pathcompanion.item import Item, Modifier, parse_item
from pathcompanion.moment import advise
from pathcompanion.plan import make_plan
from pathcompanion.pob import Build, Skill, parse_build
from pathcompanion.settings import save_folder, save_setting
from pathcompanion.verdict import judge, outfit_now, wear_checks
from test_equipment import XML


def rare(item_class, base, *lines, **fields):
    return Item(item_class, "Rare", f"Old {base}", base, modifiers=[Modifier("", lines=[line]) for line in lines], **fields)


class VerdictTest(unittest.TestCase):
    def judge(self, item, worn=None, slots=(), level=70, goal=75):
        me = Build("Duelist", "", level, worn or {}, {}, [])
        data = parse(json.dumps({"name": "Meta", "passives": [], "inventory_slots": list(slots)}).encode())
        return advise(item, me, make_plan(me, data, goal=goal), goal)

    def test_resistances_that_are_missing_count(self):
        worn = {"Belt": rare("Belts", "Long Belt", "+10% to Fire Resistance")}
        better = self.judge(rare("Belts", "Heavy Belt", "+30(26-30)% to Fire Resistance"), worn)[0]
        self.assertEqual((better.kind, better.advice, better.current), ("better", "Worth wearing now", "Old Long Belt"))
        self.assertIn("Goal 75%", str(better.lines))
        self.assertEqual(self.judge(rare("Belts", "Heavy Belt", "+30 to maximum Mana"), worn)[0].kind, "worse")
        self.assertEqual(self.judge(rare("Belts", "Heavy Belt"), worn, goal=0)[0].kind, "same")

    def test_what_the_build_asks_for_counts(self):
        slot = {"inventory_id": "Belt1", "additional_text": "Heavy Belt\n+100 to maximum Life\n+30 to Strength"}
        worn = {"Belt": rare("Belts", "Long Belt", "+40 to maximum Life", "+30% to Fire Resistance")}
        found = self.judge(rare("Belts", "Heavy Belt", "+90 to maximum Life", "+30 to all Attributes"), worn, [slot])[0]
        self.assertEqual(found.kind, "mixed")  # se acerca a la build, pero pierde una resistencia que falta
        self.assertIn(("Build: +100 to maximum Life", "This 90 · Yours 40", "better"), found.lines)
        self.assertIn(("Build: +30 to Strength", "This 30 · Yours 0", "better"), found.lines)
        self.assertEqual(self.judge(rare("Belts", "Heavy Belt", "+90 to maximum Life"), worn, [slot], goal=0)[0].kind, "better")

    def test_the_unique_of_the_build(self):
        slot = {"inventory_id": "Helm1", "unique_name": "Goldrim"}
        goldrim = Item("Helmets", "Unique", "Goldrim", "Felt Cap", modifiers=[Modifier("", lines=["+30% to all Elemental Resistances"])])
        self.assertTrue(self.judge(goldrim, {}, [slot])[0].title.startswith("The piece your build uses"))
        other = rare("Helmets", "Felt Cap", "+45% to Fire Resistance")
        self.assertEqual(self.judge(other, {"Helmet": goldrim}, [slot])[0].title, "You already wear the piece your build uses")
        self.assertEqual(self.judge(goldrim, {"Helmet": goldrim}, [slot])[0].title, "You are already wearing it")

    def test_other_runes_on_the_same_piece_count(self):
        def gloves(*runes):
            item = rare("Gloves", "Plate Gauntlets", "+80 to maximum Life")
            item.modifiers = [Modifier("rune", lines=[line]) for line in runes] + item.modifiers
            return item

        slot = {"inventory_id": "Gloves1", "additional_text": "Old Plate Gauntlets\nPlate Gauntlets\n+80 to maximum Life"}
        fire = gloves("+14% to Fire Resistance")
        for slots in ([], [slot]):  # también si es la pieza de la build
            found = self.judge(fire, {"Gloves": gloves()}, slots)[0]
            self.assertEqual((found.kind, found.title), ("better", "Upgrade for your plan"))
        self.assertEqual(self.judge(gloves(), {"Gloves": fire})[0].kind, "worse")
        # Dos runas iguales pueden venir juntas o separadas, y «Bonded» no se cuenta.
        pair = gloves("+7% to Fire Resistance", "+7% to Fire Resistance", "Bonded: +20 to maximum Life")
        self.assertEqual(self.judge(pair, {"Gloves": fire})[0].title, "You are already wearing it")

    def test_says_when_it_cannot_be_worn(self):
        sword = rare("Two Hand Swords", "Claymore", requires="Level 80, 59 Str")
        found = self.judge(sword, {})[0]
        self.assertEqual((found.when, found.advice), ("never", "Your plan never gives you enough attributes to wear it"))
        self.assertIn("Requires level 80", str(found.moments))
        self.assertIn("At best you would lack", str(found.moments))
        # Lo que se quita también cuenta: el cinturón actual sostiene el casco.
        worn = {"Helmet": rare("Helmets", "Decorated Helm"), "Belt": rare("Belts", "Long Belt", "+60 to all Attributes")}
        found = self.judge(rare("Belts", "Heavy Belt", "+30% to Fire Resistance"), worn)[0]
        self.assertEqual((found.when, found.title), ("never", "Trade-off, overall better: more resistances, less life"))
        self.assertIn("Helmet (Old Decorated Helm)", str(found.moments))

    # Un casco que exige 42 de Strength y Dexterity, y un cinturón que las da
    HELM = {"inventory_id": "Helm1", "additional_text": "Decorated Helm\n+60 to maximum Life"}

    def test_gear_to_come_counts(self):
        """El objeto se puede llevar ya, pero dejaría sin atributos a una pieza que viene en el plan."""
        worn = {"Belt": rare("Belts", "Long Belt", "+60 to all Attributes")}
        life = rare("Belts", "Heavy Belt", "+200 to maximum Life")
        found = self.judge(life, worn, [self.HELM])[0]
        # Mientras no llegue esa pieza, compensa: se dice hasta cuándo y qué hacer después.
        self.assertEqual((found.when, found.temporary, found.advice), ("now", True, "Worth wearing now, but only until you equip Decorated Helm"))
        (text, detail, _), = found.moments
        self.assertTrue(text.startswith("Then you would lack"))
        self.assertEqual(detail, "Keep Old Long Belt and put it back on by then")
        self.assertEqual(self.judge(life, worn)[0].kind, "better")
        # Con los atributos suficientes no hay aviso, y si los que da faltaban, cuentan a favor.
        self.assertFalse(self.judge(rare("Belts", "Heavy Belt", "+50 to all Attributes"), worn, [self.HELM])[0].temporary)
        found = self.judge(rare("Belts", "Heavy Belt", "+50 to all Attributes"), {}, [self.HELM])[0]
        self.assertEqual(found.kind, "better")
        self.assertIn("you will need", str(found.lines))

    def test_a_piece_that_is_replaced_before_does_not_matter(self):
        worn = {"Belt": rare("Belts", "Long Belt", "+60 to all Attributes")}
        belt = {"inventory_id": "Belt1", "additional_text": "Heavy Belt\n+60 to all Attributes", "level_interval": [80, 100]}
        life = rare("Belts", "Heavy Belt", "+200 to maximum Life")
        found = self.judge(life, worn, [belt, self.HELM | {"level_interval": [90, 100]}])[0]
        self.assertEqual((found.when, found.advice), ("now", "Worth wearing now, until level 80"))
        self.assertEqual(found.moments, [("Keep Old Long Belt: your build needs it later", "From level 80", "")])
        # Si el casco llega antes que el otro cinturón, manda el casco.
        self.assertIn("only until you equip Decorated Helm", self.judge(life, worn, [belt, self.HELM])[0].advice)

    def test_worth_wearing_later(self):
        belt = rare("Belts", "Heavy Belt", "+30% to Fire Resistance", requires="Level 62")
        unique = {"inventory_id": "Belt1", "unique_name": "Headhunter"}
        found = self.judge(belt, level=40)[0]
        self.assertEqual((found.when, found.temporary, found.level, found.advice), ("later", False, 62, "Worth wearing from level 62"))
        self.assertIn(("Requires level 62", "You are level 40", "worse"), found.moments)
        found = self.judge(belt, slots=[unique], level=40)[0]
        self.assertEqual((found.when, found.temporary, found.advice), ("later", True, "Worth wearing from level 62, until you get Headhunter"))
        self.assertIn("Then your build uses that one", str(found.moments))
        # La build ya usaría otra a ese nivel: solo sirve si no se tiene.
        soon = {"inventory_id": "Belt1", "additional_text": "Heavy Belt\n+60 to maximum Life", "level_interval": [50, 100]}
        found = self.judge(belt, slots=[soon], level=40)[0]
        self.assertEqual((found.when, found.advice), ("maybe", "Worth wearing from level 62, only if you do not have Heavy Belt by then"))

    def test_another_piece_of_the_plan_makes_it_possible(self):
        belt = {"inventory_id": "Belt1", "additional_text": "Heavy Belt\n+60 to all Attributes", "level_interval": [80, 100]}
        found = self.judge(rare("Helmets", "Decorated Helm", "+100 to maximum Life"), slots=[belt])[0]
        self.assertEqual((found.when, found.advice), ("later", "Worth wearing once you equip Heavy Belt"))
        self.assertIn("You would lack", str(found.moments))

    def test_needed_only_when_the_goal_goes_up(self):
        """Ahora le sobran resistencias, pero al avanzar la campaña faltarán."""
        worn = {"Belt": rare("Belts", "Rawhide Belt", "+45% to Fire Resistance", "+20 to maximum Life")}
        belt = rare("Belts", "Rawhide Belt", "+80% to Fire Resistance")
        belt.name = "Other"
        slots = [{"inventory_id": "Helm1", "additional_text": "Felt Cap", "level_interval": [70, 100]}]
        found = self.judge(belt, worn, slots, level=10)[0]
        self.assertEqual((found.when, found.advice), ("later", "Worth wearing from level 70"))
        self.assertIn("Not worth it before then", str(found.moments))

    def test_not_worth_it(self):
        worn = {"Belt": rare("Belts", "Long Belt", "+40% to Fire Resistance")}
        found = self.judge(rare("Belts", "Heavy Belt", "+10% to Fire Resistance"), worn)[0]
        self.assertEqual((found.when, found.advice), ("no", "You can wear it now, but it is not worth it"))
        found = self.judge(rare("Belts", "Heavy Belt", "+10% to Fire Resistance", requires="Level 80"), worn)[0]
        self.assertEqual((found.when, found.advice), ("no", "You could wear it from level 80, but it is not worth it"))

    def test_the_piece_of_the_build_is_not_temporary(self):
        slot = {"inventory_id": "Helm1", "unique_name": "Goldrim"}
        rings = {"Ring 1": rare("Rings", "Ruby Ring", "+50 to all Attributes")}
        found = self.judge(Item("Helmets", "Unique", "Goldrim", "Felt Cap", requires="Level 75"), rings, [slot])[0]
        self.assertEqual((found.when, found.temporary, found.advice, found.title), ("later", False, "Worth wearing from level 75", "The piece your build uses"))

    def test_checks_without_a_plan(self):
        worn = {"Helmet": rare("Helmets", "Decorated Helm"), "Belt": rare("Belts", "Long Belt", "+60 to all Attributes")}
        me = Build("Duelist", "", 70, worn, {}, [])
        lines = wear_checks(rare("Belts", "Heavy Belt"), me, outfit_now(me))["Belt"]
        self.assertTrue(lines[0][0].startswith("You would lack"))
        self.assertIn("Helmet (Old Decorated Helm)", lines[0][1])
        self.assertEqual(wear_checks(rare("Belts", "Heavy Belt", "+60 to all Attributes"), me, outfit_now(me)), {"Belt": []})
        self.assertEqual(wear_checks(worn["Belt"], me, outfit_now(me)), {"Belt": []})

    def test_the_other_hand_stops_counting(self):
        """Un arma a dos manos quita el escudo, con los atributos que daba."""
        worn = {"Helmet": rare("Helmets", "Decorated Helm"), "Weapon 1": rare("One Hand Swords", "Sanctuary Sword", "+200 to Strength"),
                "Weapon 2": rare("Foci", "Twig Focus", "+200 to all Attributes")}
        me = Build("Duelist", "", 70, worn, {}, [])
        bow = rare("Bows", "Crude Bow", "+200 to Strength")
        self.assertIn("Dexterity", wear_checks(bow, me, outfit_now(me))["Weapon 1"][0][0])

    def test_both_hands(self):
        worn = {"Weapon 1": rare("One Hand Swords", "Sanctuary Sword", "+200 to all Attributes"), "Weapon 2": rare("One Hand Swords", "Sanctuary Sword", "+200 to all Attributes")}
        self.assertIn("cannot hold it", str(self.judge(rare("Two Hand Swords", "Claymore"), worn)[0].moments))
        self.assertIn("take off Old Sanctuary Sword", str(self.judge(rare("Bows", "Crude Bow"), worn)[0].lines))

    def test_other_items(self):
        self.assertEqual(self.judge(rare("Jewels", "Ruby", "+5 to Strength")), [])
        self.assertIn("Identify", self.judge(rare("Rings", "Ruby Ring", flags=["Unidentified"]))[0].title)
        self.assertEqual({v.slot for v in self.judge(rare("Rings", "Ruby Ring"))}, {"Ring 1", "Ring 2"})

    def test_text_from_the_game(self):
        item = parse_item("Item Class: Belts\nRarity: Rare\nDoom Lash\nHeavy Belt\n--------\nRequires: Level 65\n--------\nItem Level: 75\n--------\n"
                          '{ Suffix Modifier "of the Volcano" (Tier: 2) }\n+38(36-40)% to Fire Resistance')
        self.assertEqual(self.judge(item)[0].kind, "better")
        self.assertEqual(self.judge(item, level=60)[0].advice, "Worth wearing from level 65")


class DamageTest(unittest.TestCase):
    """Con cifras calculadas a mano. Claymore: 79 de daño físico medio, 5 % de crítico y 1,2 ataques por segundo."""

    SWORD = "Metadata/Items/Gems/SkillGemEviscerate"  # cuerpo a cuerpo, con espada
    SPELL = "Metadata/Items/Gems/SkillGemFireball"

    def change(self, slot, item, worn=None, gem=SWORD, level=10, passives=None):
        me = Build("Duelist", "", 70, worn or {"Weapon 1": rare("Two Hand Swords", "Claymore")}, passives or {}, [Skill(gem, level=level)])
        found = compare(me, me.equipment | {slot: item}, slot)
        return found[0].percent if found else None

    def check(self, expected, *arguments, **options):
        self.assertAlmostEqual(self.change(*arguments, **options), expected, 3)

    def test_attacks(self):
        self.check(20, "Weapon 1", rare("Two Hand Swords", "Claymore", "20% increased Physical Damage"))
        self.check(100 * 21 / 79, "Weapon 1", rare("Two Hand Swords", "Claymore", "Adds 11 to 31 Physical Damage"))
        self.check(100 * 10 / 79, "Ring 1", rare("Rings", "Ruby Ring", "Adds 5 to 15 Fire Damage to Attacks"))
        self.check(10, "Ring 1", rare("Rings", "Ruby Ring", "10% increased Attack Speed"))
        self.check(100 * (1.1 / 1.05 - 1), "Ring 1", rare("Rings", "Ruby Ring", "100% increased Critical Hit Chance"))
        self.check(100 * (1.42 / 1.33 - 1), "Ring 1", rare("Rings", "Ruby Ring", "+1 to Level of all Melee Skills"))
        # Los aumentos se suman entre sí, no se multiplican.
        worn = {"Weapon 1": rare("Two Hand Swords", "Claymore"), "Belt": rare("Belts", "Long Belt", "50% increased Attack Damage")}
        self.check(20, "Ring 1", rare("Rings", "Ruby Ring", "30% increased Melee Damage"), worn)

    def test_what_does_not_apply(self):
        for line in ("30% increased Spell Damage", "20% increased Cast Speed", "30% increased Damage with Bows", "Adds 5 to 15 Fire Damage to Spells",
                     "30% increased Fire Damage", "Minions deal 30% increased Damage", "+2 to Level of all Projectile Skills", "20% increased Attack Speed while Dual Wielding"):
            self.check(0, "Ring 1", rare("Rings", "Ruby Ring", line))
        self.assertEqual(ignored(rare("Rings", "Ruby Ring", "30% increased Damage while on Low Life", "+30 to maximum Life", "10% increased Attack Speed")),
                         ["30% increased Damage while on Low Life"])

    def test_spells(self):
        wand = {"Weapon 1": rare("Wands", "Attuned Wand")}
        self.check(30, "Ring 1", rare("Rings", "Ruby Ring", "30% increased Spell Damage"), wand, self.SPELL)
        self.check(100 * (96.5 / 82.5 - 1), "Ring 1", rare("Rings", "Ruby Ring", "+1 to Level of all Fire Spell Skills"), wand, self.SPELL)
        self.check(20, "Weapon 1", rare("Wands", "Attuned Wand", "20% increased Cast Speed"), wand, self.SPELL)

    def test_the_game_text_already_includes_its_own_modifiers(self):
        shown = [("Physical Damage", "100-216 (augmented)"), ("Critical Hit Chance", "5.00%"), ("Attacks per Second", "1.20")]
        self.check(100, "Weapon 1", rare("Two Hand Swords", "Claymore", "100% increased Physical Damage", properties=shown))
        self.check(20, "Weapon 1", rare("Two Hand Swords", "Claymore", properties=[("Quality", "20")]))

    def test_weapons_that_cannot_be_used(self):
        self.assertIsNone(self.change("Weapon 1", rare("Bows", "Crude Bow")))
        data = parse(json.dumps({"name": "Meta", "passives": [], "skills": [{"id": self.SWORD}, {"id": self.SPELL}]}).encode())
        me = Build("Duelist", "", 70, {"Weapon 1": rare("Two Hand Swords", "Claymore", "+300 to all Attributes")}, {}, [Skill(self.SWORD, level=10)])
        found = judge(rare("Rings", "Ruby Ring", "20% increased Attack Speed"), me, make_plan(me, data), 0)[0]
        self.assertEqual(found.kind, "better")
        self.assertIn(("Eviscerate", "+20%", "better"), found.skills)
        self.assertIn(("Fireball (You do not have it yet)", "same", ""), found.skills)
        self.assertIn(("Damage +10%", "Estimated average of 2 skills", "better"), found.lines)
        found = judge(rare("Bows", "Crude Bow"), me, make_plan(me, data), 0)[0]
        self.assertEqual(found.kind, "worse")
        self.assertIn(("Eviscerate", "Cannot be used with it", "worse"), found.skills)

    def test_life(self):
        me = Build("Duelist", "", 72, {"Belt": rare("Belts", "Long Belt", "+100 to maximum Life", "10% increased maximum Life"),
                                       "Helmet": rare("Helmets", "Felt Cap", "+50 to maximum Energy Shield", properties=[("Energy Shield", "80")])}, {}, [])
        life, shield = pool(me, me.equipment, 50)
        self.assertAlmostEqual(life, (28 + 12 * 71 + 100 + 100) * 1.1)
        self.assertEqual(shield, 80)  # el casco ya muestra el suyo


class PlansTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.file = Path(folder.name) / "test.db"
        self.folder = Path(folder.name) / "BuildPlanner"
        self.folder.mkdir()
        self.write("one", "Goldrim")
        self.db = open_database(self.file)
        self.addCleanup(self.db.close)
        save_folder(self.db, str(self.folder))
        self.plans = Plans(lambda: open_database(self.file))

    def write(self, name, unique):
        (self.folder / f"{name}.build").write_text(json.dumps({"name": name, "passives": [], "skills": [], "inventory_slots": [
            {"inventory_id": "Helm1", "unique_name": unique}]}))

    def test_goal_plan_and_checks(self):
        with self.assertRaisesRegex(BuildError, "Add your character"):
            self.plans.load()
        self.assertEqual(self.plans.goal(), "")
        character = equipment.import_build(self.db, "Prueba", parse_build(XML))
        with self.assertRaisesRegex(BuildError, "No goal"):
            self.plans.load()
        equipment.save_goal(self.db, character, "one.build")
        found = self.plans.load()
        self.assertIs(self.plans.load().plan, found.plan)
        step = found.plan.phases[0].steps[0].key
        self.plans.check("one.build", [step], True)
        self.assertEqual((self.plans.load().checks, found.checks), ({step}, set()))
        self.assertEqual(found.judge(Item("Helmets", "Unique", "Goldrim", "Felt Cap"))[0].kind, "better")
        # Al cambiar la build, el plan se rehace y las marcas que ya no valen se olvidan.
        self.plans.check("one.build", ["otro"], True)
        self.write("one", "Temporalis")
        self.assertIsNot(self.plans.load().plan, found.plan)
        self.assertNotIn("otro", equipment.load_checks(self.db, character, "one.build"))

    def test_equipping_moves_the_plan_forward(self):
        (self.folder / "one.build").write_text(json.dumps({"name": "one", "passives": [], "skills": [], "inventory_slots": [
            {"inventory_id": "Belt1", "additional_text": "Doom Lash\nHeavy Belt\n+100 to maximum Life\n+30% to Fire Resistance"}]}))
        character = equipment.import_build(self.db, "Prueba", parse_build(XML))

        def wear(*lines):
            before = self.plans.gear_steps()
            equipment.equip(self.db, character, "Belt", "Item Class: Belts\nRarity: Rare\nOther Name\nLong Belt\n--------\nItem Level: 75\n--------\n"
                            + "\n".join(f'{{ Suffix Modifier "x" (Tier: 2) }}\n{line}' for line in lines))
            return self.plans.advances(before, "Belt")

        self.assertEqual(wear("+100 to maximum Life"), [])  # sin objetivo no hay plan
        equipment.save_goal(self.db, character, "one.build")
        self.assertEqual(wear("+20 to maximum Life"), [])
        title = "Belt: Doom Lash"
        self.assertIn(title, self.plans.gear_steps())
        self.assertEqual(wear("+95 to maximum Life"), [f"Plan step closer: {title}. Modifiers done: 1, 0 before."])
        self.assertIn(f"Plan step completed: {title}.", wear("+95 to maximum Life", "+30(26-30)% to Fire Resistance"))
        self.assertNotIn(title, self.plans.gear_steps())
        self.assertEqual(wear("+20 to maximum Life"), [])  # al quitársela, el paso vuelve
        self.assertIn(title, self.plans.gear_steps())

    def test_going_straight_is_chosen_for_each_plan(self):
        for name in ("one", "two"):
            (self.folder / f"{name}.build").write_text(json.dumps({"name": name, "ascendancy": "Ranger1", "passives": [
                {"id": "evasion11", "level_interval": [1, 95]}, {"id": "dexterity25"}]}))
        character = equipment.import_build(self.db, "Prueba", parse_build(XML))
        equipment.save_direct(self.db, character, "one.build", True)

        def notes(name):
            return " ".join(self.plans.load(name).plan.notes)

        self.assertIn("Goes straight", notes("one.build"))
        self.assertIn("Follows the levelling stages", notes("two.build"))
        equipment.rename_build(self.db, "one.build", "three.build")
        self.assertEqual([equipment.load_direct(self.db, character, f"{n}.build") for n in ("one", "two", "three")], [False, False, True])
        equipment.save_direct(self.db, character, "three.build", False)
        self.assertFalse(equipment.load_direct(self.db, character, "three.build"))

    def test_rename_and_missing_file(self):
        character = equipment.import_build(self.db, "Prueba", parse_build(XML))
        equipment.save_goal(self.db, character, "one.build")
        equipment.save_checks(self.db, character, "one.build", ["paso"], {})
        equipment.rename_build(self.db, "one.build", "two.build")
        self.assertEqual((self.plans.goal(), equipment.load_checks(self.db, character, "two.build")), ("two.build", {"paso": ""}))
        with self.assertRaisesRegex(BuildError, "no longer"):
            self.plans.load()
        equipment.save_goal(self.db, character, "")
        self.assertEqual(self.plans.goal(), "")

    def test_the_saved_plan_follows_the_phase(self):
        character = equipment.import_build(self.db, "Prueba", parse_build(XML))
        (self.folder / "one.build").write_text(json.dumps({"name": "one", "passives": [], "skills": [], "inventory_slots": [
            {"inventory_id": "Helm1", "unique_name": "Goldrim"}, {"inventory_id": "Boots1", "unique_name": "Wanderlust"}]}))
        equipment.save_goal(self.db, character, "one.build")
        self.assertEqual((self.plans.follow(), len(list(self.folder.iterdir()))), ("", 1))  # sin guardarlo no se crea nada
        path, existed = self.plans.save_file("one.build")
        self.assertEqual((path.name, existed), ("one · plan.build", False))
        self.assertEqual(self.plans.save_file("one.build"), (path, True))

        def note(name):
            return next(s for s in parse(path.read_bytes())["inventory_slots"] if s.get("unique_name") == name)["additional_text"]

        before = [k for s in self.plans.load().plan.phases[0].steps for k in s.parts or [s.key]]
        self.assertIn("AT YOUR LEVEL: get it when you can\nPhase 2 of ", note("Goldrim"))
        self.plans.check("one.build", before, True)
        self.assertEqual(self.plans.follow(), "")
        self.assertIn("DO NOW: get it", note("Goldrim"))
        step = next(s for p in self.plans.load().plan.phases for s in p.steps if "Goldrim" in s.title)
        self.plans.check("one.build", [step.key], True)
        self.assertEqual(self.plans.follow(), "")
        self.assertNotIn("get it", next(s for s in parse(path.read_bytes())["inventory_slots"] if s["unique_name"] == "Goldrim").get("additional_text", ""))
        stamp = path.stat().st_mtime_ns
        self.plans.follow()
        self.assertEqual(path.stat().st_mtime_ns, stamp)  # sin cambios no se escribe
        # Al cambiar de nombre la build, su plan sigue siendo el mismo archivo.
        (self.folder / "one.build").rename(self.folder / "two.build")
        equipment.rename_build(self.db, "one.build", "two.build")
        self.plans.check("two.build", [step.key], False)
        self.assertEqual(self.plans.follow(), "")
        self.assertIn("DO NOW: get it", note("Goldrim"))

    def test_a_saved_plan_changed_by_someone_else_is_left_alone(self):
        character = equipment.import_build(self.db, "Prueba", parse_build(XML))
        equipment.save_goal(self.db, character, "one.build")
        path, _ = self.plans.save_file("one.build")
        path.write_text(edited := json.dumps({"name": "mine", "passives": []}))
        self.assertIn("no longer follows", self.plans.follow())
        self.assertEqual((path.read_text(), self.plans.follow()), (edited, ""))  # y solo se avisa una vez
        again, existed = self.plans.save_file("one.build")
        self.assertEqual((again.name, existed, path.read_text()), ("one · plan (2).build", False, edited))
        again.unlink()
        self.assertEqual((self.plans.follow(), again.exists()), ("", False))  # si se borra, no vuelve solo
        self.assertEqual(self.plans.unlinked("one.build"), "")
        # Sin el ajuste, cada vez se crea otro y ninguno cambia después.
        save_setting(self.db, "plan_follow", 0)
        names = {self.plans.save_file("one.build")[0].name for _ in range(2)}
        self.assertEqual((len(names), self.plans.follow()), (2, ""))

    def test_a_plan_saved_by_an_earlier_version_is_replaced(self):
        character = equipment.import_build(self.db, "Prueba", parse_build(XML))
        equipment.save_goal(self.db, character, "one.build")
        old = self.folder / "one · plan.build"
        self.assertEqual(self.plans.unlinked("one.build"), "")
        old.write_text(json.dumps({"name": "one · plan", "description": "Plan created by PathCompanion for level 20.", "passives": []}))
        self.assertEqual((self.plans.unlinked("one.build"), self.plans.follow()), (old.name, ""))
        with patch.object(Library.__init__, "__defaults__", (lambda path: path.unlink(),)):
            self.assertEqual(self.plans.save_file("one.build"), (old, True))
        self.assertIn("YOU ARE IN: Phase 1", old.read_text())
        self.assertEqual((self.plans.unlinked("one.build"), len(list(self.folder.iterdir()))), ("", 2))
        # El de otro personaje no se toca.
        other = equipment.import_build(self.db, "Otro", parse_build(XML))
        self.assertEqual(self.plans.unlinked("one.build", other), "")
        self.assertEqual(self.plans.save_file("one.build", other)[0].name, "one · plan (2).build")

    def test_saved_plans_are_part_of_their_build(self):
        def file(name, title, plan=False):
            return File(Path(f"{name}.build"), (), {"name": title, "description": "Plan created by PathCompanion for level 20." if plan else ""})

        one, plan, old, orphan, manual, broken = files = [
            file("one", "One"), file("saved", "Before · plan", True), file("One · plan (2)", "One · plan", True), file("Gone · plan", "Gone · plan", True),
            file("mine", "One · plan"), File(Path("broken.build"), (), None, "Damaged")]
        links = {"saved.build": ("one.build", True), "Gone · plan.build": ("gone.build", True)}
        self.assertEqual(grouped(files, links), [(one, [(plan, True), (old, False)]), (orphan, []), (manual, []), (broken, [])])
        # Nada se esconde: ni el que es el objetivo ni el plan de otro plan.
        self.assertIn((plan, []), grouped(files, links, "saved.build"))
        chained = links | {"One · plan (2).build": ("saved.build", True)}
        for goal in ("", "saved.build"):
            rows = grouped(files, chained, goal)
            self.assertEqual(sorted(f.path.name for b, plans in rows for f in (b, *(p for p, _ in plans))), sorted(f.path.name for f in files))

        character = equipment.import_build(self.db, "Prueba", parse_build(XML))
        equipment.save_goal(self.db, character, "one.build")
        self.plans.save_file("one.build")
        rows = self.plans.group(Library(self.folder).builds())
        self.assertEqual([(b.path.name, [(p.path.name, follows) for p, follows in plans]) for b, plans in rows], [("one.build", [("one · plan.build", True)])])
