import tempfile
import unittest
from pathlib import Path

from build_gemtext import build, merge
from pathcompanion.gemtext import _at_level, gem_named, gem_text
from pathcompanion.passives import all_gems

DESCRIPTIONS = """-- comentario
return {
	[1]={
		[1]={
			[1]={ [1]={ k="negate", v=1 }, limit={ [1]={ [1]="#", [2]=-1 } }, text="{0}% less damage" },
			[2]={ limit={ [1]={ [1]=1, [2]="#" } }, text="{0}% more damage" }
		},
		stats={ [1]="damage" }
	},
	[2]={
		[1]={ [1]={ [1]={ k="milliseconds_to_seconds_2dp_if_required", v=1 }, limit={ [1]={ [1]="#", [2]="#" } }, text="Lasts {0} [Second|seconds]" } },
		stats={ [1]="duration" }
	},
	[3]={
		[1]={ [1]={ [1]={ k="mystery", v=1 }, limit={ [1]={ [1]="#", [2]="#" } }, text="{0}" } },
		stats={ [1]="odd" }
	},
	["damage"]=1, ["duration"]=2, ["odd"]=3,
}
"""
SKILLS = """
skills["Blast"] = {
	name = "Blast",
	description = "Goes \\"boom\\".",
	preDamageFunc = function(a, b)
		if a then b = { 1 } end
	end,
	levels = { [1] = { cost = { Mana = 5, }, }, [2] = { cost = { Mana = 6, }, }, },
	statSets = {
		[1] = {
			label = "Blast", statDescriptionScope = "example",
			statMap = { ["damage"] = { mod("Damage", "MORE", nil, bit.bor(1, 2), 0, { type = "X" }), }, },
			constantStats = { { "duration", 1250 }, { "odd", 3 }, },
			stats = { "damage", "unlisted", },
			levels = { [1] = { -10, statInterpolation = { 1, }, }, [2] = { 20, statInterpolation = { 1, }, }, },
		},
	}
}
"""
GEMS = """return {
	["Metadata/Items/Gems/SkillGemBlast"] = {
		name = "Blast", gameId = "Metadata/Items/Gem/SkillGemBoom", grantedEffectId = "Blast", tagString = "AoE, Fire",
	},
}
"""


class BuildTest(unittest.TestCase):
    def test_build(self):
        with tempfile.TemporaryDirectory() as folder:
            folder = Path(folder)
            for name in ("Skills", "StatDescriptions"):
                (folder / name).mkdir()
            (folder / "Skills" / "act.lua").write_text(SKILLS)
            (folder / "StatDescriptions" / "example.lua").write_text(DESCRIPTIONS)
            (folder / "Gems.lua").write_text(GEMS)
            rows = build(folder)
        self.assertEqual(rows, [
            ("SkillGemBlast", "=", "SkillGemBoom"),
            ("SkillGemBoom", "AoE, Fire", 'Goes "boom".', "Cost: {5|6} Mana", "{10%|20%} {less|more} damage", "Lasts 1.25 seconds")])

    def test_merge(self):
        self.assertEqual(merge(["Hits 1 time", "Hits 2 times", "Hits 2 times"]), "Hits {1|2*2} {time|times*2}")
        self.assertEqual(merge(["", "", "5% faster"]), "{*2|5% faster}")


class GemTextTest(unittest.TestCase):
    def test_levels(self):
        line = "Hits {1|2*2|5} times"
        self.assertEqual([_at_level(line, n) for n in (1, 2, 3, 4, 40)], [f"Hits {n} times" for n in (1, 2, 2, 5, 5)])
        self.assertEqual(_at_level("{*2|5% faster}", 2), "")

    def test_real_gems(self):
        support = gem_text("Metadata/Items/Gems/SupportGemMartialTempo")
        self.assertIn("faster", support.description)
        self.assertIn("Supported Skills have 15% increased Attack Speed", support.effects)
        self.assertFalse(support.scales)
        self.assertEqual(gem_text("Metadata/Items/Gem/SkillGemRapidAttacksSupport"), support)
        low, high = gem_text("SkillGemArc", 1), gem_text("SkillGemArc")
        self.assertIn("Deals 1 to 20 Lightning Damage", low.effects)
        self.assertIn("Deals 31 to 585 Lightning Damage", high.effects)
        self.assertIsNone(gem_text("SkillGemNope"))

    def test_nothing_left_to_fill(self):
        for gem in all_gems():
            for level in (1, 20, 40):
                if gem.id and (text := gem_text(gem.id, level)):
                    self.assertNotRegex("".join((text.description, *text.effects)), r"[{}|\\\[\]]", gem.id)

    def test_named(self):
        for text in ("Arc", "Get Arc", "Add Arc", "Arc: get Arc"):
            self.assertTrue(gem_named(text).endswith("/SkillGemArc"), text)
        self.assertEqual(gem_named("Remove the skills the build does not use"), "")


if __name__ == "__main__":
    unittest.main()
