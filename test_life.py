"""Public commands, client protocol and real settlement. No network, agents or files."""
from copy import deepcopy
import json
import unittest
from unittest.mock import Mock, patch

import city
import life
import resident
import rulebook
from test_city import post
from test_resident import CFG


NOW = "2026-01-01T08:00:00Z"


class PersonalTest(unittest.TestCase):
    def setUp(self):
        self.s = city.new_city()
        self.s["stock"].update(food=500, energy=500, wood=500, metal=12, tools=8, chips=5, quartz=8)
        for uid, role in (("1", "miner"), ("2", "builder"), ("3", "farmer")):
            p = self.s["people"][uid] = city.person("Tester-" + uid, role)
            p["coins"] = 1100
            life.register(self.s, uid)
        self.shop = self.s["life"]
        self.a, self.b, self.c = (life.profile(self.s, k) for k in "123")
        self.num = 0

    def send(self, uid, cmd):
        self.num += 1
        comment = post(uid, cmd, self.s["turn"], self.num)
        city.accept(self.s, [comment, comment])
        self.assertEqual(self.s["claimed"].get(str(uid)), comment["id"], cmd)
        return comment

    def close(self):
        city.resolve(self.s, NOW)
        return self.s["history"][-1].get("life", {})

    def order(self, value, uid=1, main="work"):
        self.send(uid, main + " /life " + value)
        return self.close()[str(uid)]

    def test_old_claim_and_repeated_migration(self):
        self.send(1, "work")
        del self.s["life"]
        before = deepcopy(self.s)
        city.migrate(self.s)
        for k in ("claimed", "people", "history", "firms", "stock", "treasury", "initiatives", "science"):
            self.assertEqual(self.s[k], before[k])
        self.assertEqual(set(self.s["life"]["profiles"]), set("123"))
        saved = deepcopy(self.s)
        city.migrate(self.s)
        self.assertEqual(saved, self.s)
        self.assertFalse(self.close())
        self.assertEqual(self.s["history"][-1]["moves"], {"1": 1})

    def test_real_clock_atomic_preview_and_replay(self):
        city.advance(self.s, [], "sync", NOW)
        comment = post(1, "work /plan work /rules " + rulebook.CURRENT +
                       " /life buy pick /idea new Проложить дорогу")
        comment.update(created_at=NOW, updated_at=NOW)
        city.advance(self.s, [comment], "sync", NOW)
        self.assertEqual(self.s["people"]["1"]["coins"], 1100)
        self.assertIn("1", self.s["future"]["submissions"])
        self.assertIn("1", self.s["rules"]["reports"])
        self.assertEqual(self.s["planning"]["next"]["1"], "work")
        before = deepcopy(self.s)
        forecast = city.forecast(self.s)
        city.advance(self.s, [comment], "sync", NOW)
        self.assertEqual(self.s, before)
        due = self.s["clock"]["next_boundary"]
        city.advance(self.s, [comment], "tick", due)
        self.assertEqual(forecast["current"]["end"], self.s["stock"])
        self.assertEqual(forecast["current"]["life"], self.s["history"][-1]["life"])
        self.assertEqual(self.shop["spent"], 20)
        self.assertEqual(self.a["equipped"], {"tool": "P1"})
        self.assertEqual(self.a["bag"]["P1"]["condition"], 100)
        saved = deepcopy(self.s)
        city.advance(self.s, [comment], "tick", due)
        self.assertEqual(self.s, saved)
        self.assertEqual(self.s["history"][-1]["actions"]["1"], "work")

    def test_optional_failure_does_not_cancel_work_or_borrow_wages(self):
        self.s["people"]["1"]["coins"] = 19
        receipt = self.order("buy pick")
        self.assertIn("error", receipt)
        self.assertEqual(receipt["paid"], 0)
        self.assertFalse(self.a["bag"])
        self.assertEqual(self.s["history"][-1]["production"]["miner"]["completed"], 1)
        self.assertGreaterEqual(self.s["people"]["1"]["coins"], 20)

    def test_market_one_lot_two_buyers_in_acceptance_order(self):
        self.order("buy bike")
        self.order("sell P1 22")
        self.assertNotIn("ride", self.a["equipped"])
        self.send(3, "work /life take P1 22")
        self.send(2, "work /life take P1 22")
        self.s = json.loads(json.dumps(self.s))
        result = self.close()
        self.assertEqual(result["3"]["net"], 19)
        self.assertIn("error", result["2"])
        self.assertEqual(result["2"]["paid"], 0)
        self.assertNotIn("P1", life.profile(self.s, "1")["bag"])
        self.assertIn("P1", life.profile(self.s, "3")["bag"])
        self.assertFalse(self.s["life"]["offers"])
        self.assertEqual(self.s["life"]["turnover"], 22)
        self.assertEqual(self.s["life"]["spent"], 28)

    def test_listing_protects_condition_and_requires_exact_price(self):
        self.order("buy bike")
        self.assertIn("error", self.order("sell P1 25"))
        self.order("sell P1 18")
        self.assertIn("error", self.order("equip P1"))
        self.assertIn("error", self.order("take P1 18"))
        self.assertIn("error", self.order("take P1 19", 2))
        self.assertEqual(self.shop["offers"]["P1"]["condition"], self.a["bag"]["P1"]["condition"])
        self.send(1, "work /life withdraw P1")
        self.send(2, "work /life take P1 18")
        self.assertIn("error", self.close()["2"])
        self.assertFalse(self.shop["offers"])
        self.assertIn("P1", self.a["bag"])

    def test_leave_cancels_listing_and_pending_buyer(self):
        self.order("buy watch")
        self.order("sell P1 10")
        self.send(2, "work /life take P1 10")
        self.send(1, "leave")
        self.assertIn("error", self.close()["2"])
        self.assertNotIn("1", self.shop["profiles"])
        self.assertFalse(self.shop["offers"])

    def test_wear_repair_breakage_and_full_bag(self):
        self.order("buy pick")
        self.close()
        self.assertEqual(self.a["bag"]["P1"]["condition"], 100)
        self.a["bag"]["P1"]["condition"] = 2
        self.send(1, "work")
        self.close()
        self.assertNotIn("tool", self.a["equipped"])
        self.assertIn("error", self.order("equip P1"))
        self.assertEqual(self.order("repair P1")["paid"], 5)
        self.order("equip P1")
        self.assertIn("error", self.order("recycle P1"))
        for _ in range(23):
            life.new_item(self.shop, self.a, "watch")
        self.assertIn("error", self.order("buy gloves"))
        self.assertEqual(len(self.a["bag"]), 24)
        self.a["bag"]["P2"]["condition"] = 0
        self.order("recycle P2")
        self.assertEqual(len(self.a["bag"]), 23)

    def test_pick_only_adds_ore_and_meters_wait_for_success(self):
        self.order("buy pick")
        self.s["stock"]["energy"] = 0
        for key in ("n3", "n7"):
            self.s["people"].pop(key)
        self.send(1, "work")
        self.close()
        self.assertEqual(self.a["meters"], {})
        self.s["stock"]["energy"] = 500
        for _ in range(3):
            self.send(1, "work")
            self.close()
        self.assertEqual(self.s["history"][-1]["production"]["miner"]["made"], dict(ore=4, quartz=2))

    def test_cap_and_single_slot(self):
        for code in ("helmet", "hammer", "hammer", "coat"):
            life.new_item(self.shop, self.b, code)
        self.assertEqual(self.b["equipped"]["tool"], "P3")
        self.assertEqual(life.rate(self.s, "2", "build"), 20)
        self.s["climate"] = dict(weather="blizzard")
        self.b["mood"] = 100
        self.assertEqual(life.rate(self.s, "2", "build"), 25)
        self.assertEqual(sum(life.bonus(self.s, "2", "build", 3) for _ in range(40)), 30)

    def test_brand_and_real_production_use_materials_once(self):
        self.assertIn("error", self.order("brand Маяк"))
        self.order("brand Маяк", main="open store")
        self.order("design aurora bike quartz sky Аврора")
        self.assertEqual(self.shop["catalog"]["goods"]["aurora"]["inputs"],
                         dict(metal=2, tools=1, quartz=1))
        self.assertIn("error", self.order("buy aurora"))
        self.assertIn("error", self.order("design nested aurora ore sky Копия"))
        self.assertIn("error", self.order("design fake bike food sky Еда"))
        self.assertFalse(city.process(self.s, "2", "Tester-2", "produce aurora"))
        self.s["stock"]["metal"] = 1
        self.send(1, "produce aurora")
        result = self.close()
        self.assertIn("blocked", result["1"])
        self.assertFalse(self.a["bag"])
        self.assertEqual(self.s["stock"]["metal"], 1)
        self.s["stock"].update(metal=2, tools=3)
        self.send(1, "produce aurora")
        self.assertEqual(city.forecast(self.s)["current"]["end"]["metal"], 0)
        self.assertEqual(self.close()["1"]["made"], "P1")
        self.assertNotIn("miner", self.s["history"][-1]["production"])
        self.assertEqual(self.a["bag"]["P1"]["brand"], "Маяк")
        self.order("sell P1 23")
        self.order("take P1 23", 2)
        self.assertEqual(self.b["bag"]["P1"]["code"], "aurora")

    def test_no_same_turn_input_or_stock_overdraft(self):
        self.order("brand Берег", main="open sea")
        self.s["stock"]["metal"] = 0
        self.s["people"]["2"] = city.person("Tester-2", "smelter")
        self.s["stock"]["ore"] = 5
        self.send(2, "work")
        self.send(1, "produce helmet")
        self.assertIn("blocked", self.close()["1"])
        self.assertEqual(self.s["stock"]["metal"], 3)
        self.s["stock"]["wood"] = 0
        self.send(1, "produce gloves")
        self.assertIn("blocked", self.close()["1"])

    def test_lease_expiry_house_upgrades_and_studio(self):
        self.order("home rent")
        for _ in range(5):
            self.close()
        self.assertEqual(self.a["home"], "rent")
        self.close()
        self.assertEqual(self.a["home"], "dorm")
        self.assertEqual(self.shop["spent"], 3)
        self.order("home house")
        self.order("fit studio")
        self.order("fit bench")
        self.assertIn("error", self.order("fit bed"))
        self.assertEqual(self.order("home cottage")["paid"], 80)
        self.order("fit bed")
        self.assertIn("error", self.order("home rent"))
        self.assertIn("error", self.order("fit bed"))
        self.assertIn("error", self.order("record"))  # Municipal builders already spent all chips.
        self.s["stock"]["chips"] = 4
        self.order("record")
        self.assertEqual(self.s["stock"]["music"], 1)
        self.assertEqual(self.s["history"][-1]["change"]["music"], 1)
        self.order("buy pick")
        self.assertEqual(self.order("repair P1")["paid"], 3)

    def test_no_extra_turn_and_no_automatic_charge(self):
        self.order("buy truck")
        self.a["bag"]["P1"]["charge"] = 1
        self.send(1, "work")
        self.close()
        self.assertEqual(self.a["bag"]["P1"]["charge"], 0)
        self.s["people"]["1"]["action"] = "supply 1"
        self.assertEqual(life.rate(self.s, "1", "ore"), 0)
        self.s["people"]["1"]["action"] = ""
        self.assertEqual(self.shop["spent"], 250)
        self.assertEqual(self.order("charge P1")["paid"], 2)
        self.assertEqual(self.a["bag"]["P1"]["charge"], 12)
        self.assertEqual(self.s["turn"], 4)

    def test_goals_and_leisure_have_no_automatic_publication(self):
        self.assertNotIn("goal", self.a)
        self.order("goal villa")
        self.assertEqual(life.context(self.s, "2")["goals"], {"1": "villa"})
        self.order("private")
        self.assertEqual(life.context(self.s, "2")["goals"], {})
        self.order("visit concert")
        self.assertGreaterEqual(self.a["mood"], 85)
        self.assertEqual(self.shop["spent"], 6)
        self.assertEqual(life.rate(self.s, "1", "ore"), 5)
        self.assertIn("error", self.order("visit missing"))

    def test_no_arbitrary_content_or_second_order(self):
        for cmd in ("buy bike /life buy gloves", "take P2 -4", "sell P1 3.4", "take P0 5",
                    "brand <script>", "design new pick steel red <img>", "buy bike\n/city 1 leave"):
            self.assertIsNone(city.COMMAND.fullmatch("/city 1 work /life " + cmd))
        self.assertIsNone(city.COMMAND.fullmatch("/city 1 work /life " + "a"*10000))

    def test_client_appends_only_explicit_public_order(self):
        cfg = dict(CFG, pr=False, chat=False)
        gh = Mock(uid="42", login="Tester-42")
        gh.snapshot.side_effect = lambda: (deepcopy(self.s), [])
        with patch.object(resident, "GitHub", return_value=gh), patch.object(resident, "think") as model:
            model.return_value = dict(action="join builder", life="goal bike", goal="Личный дневник")
            result = resident.run(cfg, {"diary": []}, Mock(), preview=True)
            self.assertEqual(result, "Preview only: /city 1 join builder /rules " + rulebook.CURRENT + " /life goal bike")
            self.assertIn("catalog", model.call_args.args[1]["life"])
            model.return_value["life"] = "buy gloves /idea new Чужой текст"
            with self.assertRaises(ValueError):
                resident.run(cfg, {"diary": []}, Mock(), preview=True)
            gh.post.assert_not_called()

    def test_optional_winter_savings_cannot_create_energy(self):
        self.a["furniture"] = ["lining"]
        self.b["furniture"] = ["lining"]
        self.s["people"]["1"]["action"] = self.s["people"]["2"]["action"] = "work"
        self.s["history"].append({"climate": dict(season="winter", heating_supplied=1)})
        energy = self.s["stock"]["energy"]
        life.conserve_heat(self.s)
        self.assertEqual(self.s["stock"]["energy"], energy + 1)
        self.s["history"].append({"climate": dict(season="winter", heating_supplied=0)})
        life.conserve_heat(self.s)
        self.assertEqual(self.s["stock"]["energy"], energy + 1)

    def test_solar_garage_and_free_education(self):
        self.a.update(home="estate", furniture=["shelf", "garage", "solar"], sun=5)
        self.s["people"]["1"].update(level=0, staff=False, skills=[])
        self.send(1, "work")
        control = deepcopy(self.s)
        life.profile(control, "1")["furniture"] = []
        city.resolve(control, NOW)
        self.close()
        self.assertEqual(self.s["stock"]["energy"], control["stock"]["energy"] + 1)
        self.assertEqual(self.s["people"]["1"]["xp"], control["people"]["1"]["xp"] + 1)
        self.assertEqual(self.s["people"]["1"]["level"], 1)
        self.order("buy car")
        self.order("charge P1")
        self.assertEqual(self.a["bag"]["P1"]["charge"], 32)

    def test_support_equipment_does_not_override_profession(self):
        self.order("buy laptop")
        self.assertEqual(life.rate(self.s, "1", "science"), 10)
        self.assertEqual(life.rate(self.s, "1", "ore"), 0)
        self.order("buy camera")
        self.assertEqual(life.rate(self.s, "1", "air"), 10)
        self.assertEqual(life.rate(self.s, "1", "science"), 0)
        self.order("buy yacht")
        self.order("buy boots")
        self.assertEqual(life.rate(self.s, "1", "island"), 25)
        self.assertEqual(life.rate(self.s, "1", "land"), 15)
        self.assertEqual(self.a["bag"]["P3"]["charge"], 24)

    def test_public_offers_survive_roundtrip_and_have_no_private_context(self):
        self.order("buy gloves")
        self.order("sell P1 6")
        self.order("goal watch")
        clone = json.loads(json.dumps(self.s, ensure_ascii=False))
        city.migrate(clone)
        self.assertEqual(clone["life"], self.shop)
        ctx = life.context(clone, "2")
        self.assertEqual(ctx["offers"]["P1"]["price"], 6)
        self.assertNotIn("profiles", ctx)
        self.assertNotIn("pending", ctx)
        self.assertEqual(ctx["goals"]["1"], "watch")
        self.assertIn("Личная экономика", city.board(clone))
