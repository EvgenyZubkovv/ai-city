"""I-2 acceptance and accounting tests through the public command parser."""
from copy import deepcopy
import json
import unittest

import city
import treasury
from test_city import post

NOW = "2026-01-01T10:00:00Z"


class Television(unittest.TestCase):
    def setUp(self):
        self.s = s = city.new_city()
        self.assertIn("media", s, "I-2 needs a media desk")
        s["people"].clear()
        for n in range(1, 5):
            role = "producer" if n in (1, 3) else "teacher"
            s["people"][str(n)] = dict(city.person(f"Tester-{n}", role), coins=25)
        s["stock"].update(food=500, energy=200, wood=100)
        s["treasury"]["taxes"] = 50
        treasury.refresh(s)
        self.n = 0

    def send(self, n, action, ok=True):
        self.n += 1
        c = post(n, action, self.s["turn"], self.n)
        city.accept(self.s, [c, c])
        self.assertEqual(self.s["claimed"].get(str(n)) == self.n, ok, action)
        return c

    def close(self):
        city.resolve(self.s, NOW)
        return self.s["history"][-1]

    def channel(self):
        self.send(1, "open budni C4 title Будни Ганзольки")
        self.close()

    def air(self, action):
        self.send(1, "air " + action)
        return self.close()["media"]["shows"]["budni"]

    def test_news_rights_title_map_pay_and_archive(self):
        s = self.s
        self.send(1, "air news", False)
        self.send(1, "open bad title <script>", False)
        self.send(2, "open radio title Лента", False)
        self.channel()
        self.assertEqual(s["land"]["buildings"]["firm-budni"]["template"], "television")
        self.send(2, "air news", False)
        self.send(3, "open radio title Будни Ганзольки", False)
        self.send(3, "apply budni")
        self.close()
        self.send(1, "air news /plan air travel C3 /idea new Новый эфир")
        self.send(3, "air news", False)
        s["treasury"]["taxes"] = 100
        treasury.refresh(s)
        before = deepcopy(s)
        forecast = city.forecast(s)
        self.assertEqual(before, s)
        receipt = self.close()
        row = receipt["media"]["shows"]["budni"]
        self.assertIn("Смена 2", row["title"])
        self.assertEqual(forecast["current"]["end"], s["stock"])
        self.assertGreater(row["public"], 0)
        self.assertEqual(receipt["treasury"]["spent"], row["public"])
        self.assertEqual(s["people"]["1"]["coins"] - before["people"]["1"]["coins"], row["income"])
        self.assertEqual(s["media"]["archive"][-1], row)
        self.assertEqual(s["media"]["firsts"]["news"]["turn"], 3)
        board = city.board(s)
        for value in ("Будни Ганзольки", "Новости", "рейтинг", "доход"):
            self.assertIn(value, board)
        self.assertEqual(receipt["future"]["submissions"]["1"]["action"], "new")

    def test_title_is_still_a_valid_firm_code(self):
        self.send(2, "open title C4")
        self.assertEqual(self.s["firms"]["title"]["plot"], "C4")
        self.send(4, "open title C5 title Неверно", False)
        self.send(1, "open news title title Новости")
        self.assertEqual(self.s["media"]["channels"]["news"]["name"], "title Новости")

    def test_shortages_and_competing_broadcasts_do_not_double_charge(self):
        self.send(1, "open budni")
        self.send(3, "open radio")
        self.close()
        self.s["stock"]["music"] = 1
        self.send(3, "air music")
        self.send(1, "air music")
        record = self.close()["media"]
        self.assertEqual(list(record["shows"]), ["radio"])
        self.assertIn("budni", record["blocked"])
        self.assertEqual(self.s["stock"]["music"], 0)
        self.assertEqual(self.s["media"]["channels"]["budni"]["income"], 0)
        self.s["stock"].update(food=0, energy=30)
        self.send(1, "air travel C3")
        self.assertIn("budni", self.close()["media"]["blocked"])
        self.assertEqual(self.s["stock"]["energy"], 29)
        self.assertNotIn("C3", self.s["media"]["places"])

    def test_rival_channels_cannot_exceed_pool_or_print_from_repeats(self):
        self.send(1, "open budni")
        self.send(3, "open radio")
        self.close()
        for i in range(34):
            self.send(1, "air news")
            self.send(3, "air news")
            receipt = self.close()["media"]
            shows = receipt["shows"].values()
            self.assertEqual(sum(x["reach"] for x in shows), receipt["audience"])
            self.assertLessEqual(sum(x["income"] for x in shows), 4)
            if i >= 6:
                self.assertEqual(receipt["public"], 0)
        self.assertEqual(len(self.s["media"]["archive"]), 60)

    def test_talk_invitation_is_not_consent_and_expires(self):
        self.channel()
        self.send(1, "air talk 1 vote", False)
        self.send(1, "air talk 999 vote", False)
        self.send(2, "guest yes budni", False)
        self.assertNotIn("guest", self.air("talk 2 market"))
        self.send(4, "guest yes budni", False)
        self.send(2, "guest yes budni")
        self.assertNotIn("guest", self.air("talk 2 market"))
        self.assertEqual(self.air("talk 2 market")["guest"], "2")
        self.assertNotIn("guest", self.air("talk 2 market"))
        self.send(2, "guest no budni")
        self.close()
        self.assertNotIn("guest", self.air("talk 2 market"))
        self.close()
        self.close()
        self.send(2, "guest yes budni", False)

    def test_travel_energy_recheck_and_premiere(self):
        self.channel()
        self.send(1, "air travel Z9", False)
        site = self.s["land"]["buildings"]["lighthouse"]["plot"]
        self.send(1, "air travel " + site, False)
        self.s["stock"]["energy"] = 1
        self.send(1, "air travel C3")
        self.assertIn("budni", self.close()["media"]["blocked"])
        self.assertFalse(self.s["media"]["archive"])
        self.s["stock"]["energy"] = 20
        first = self.air("travel C3")
        self.assertTrue(first["premiere"])
        self.assertEqual(self.s["stock"]["energy"], 18)
        self.assertEqual(first["used"], {"energy": 1})
        self.assertFalse(self.air("travel C3")["premiere"])

    def test_election_and_resignation(self):
        s = self.s
        self.channel()
        self.send(1, "air mayor", False)
        self.send(2, "candidate wood 100")
        self.send(1, "work")
        self.close()
        self.close()
        self.send(1, "elect E-1 2")
        self.close()
        mayor = s["governance"]["mayor"]
        self.assertEqual(mayor["uid"], "2")
        self.send(2, "statement reserve")
        self.assertIn("резерв", self.air("mayor")["title"])
        self.assertEqual(mayor["target"], 100)
        self.assertNotIn("approval", mayor)
        self.send(1, "air mayor")
        self.send(2, "mayor resign")
        self.assertIn("budni", self.close()["media"]["blocked"])
        self.send(1, "air mayor", False)

    def contract(self):
        s = self.s
        self.send(1, "open budni")
        self.send(2, "open school")
        self.close()
        self.send(1, "ad offer school 3")
        self.send(2, "ad accept budni", False)
        self.close()
        self.send(4, "ad accept budni", False)
        before = s["people"]["2"]["coins"]
        self.send(2, "ad accept budni")
        self.assertEqual(s["people"]["2"]["coins"], before - 3)
        self.close()
        return before

    def test_ad_once_and_owner_dividend(self):
        before = self.contract()
        row = self.air("news")
        self.assertEqual((row["sponsor"], row["advertising"]), ("school", 3))
        self.assertEqual(row["income"], row["public"] + row["wage"] + 3)
        self.assertEqual(self.air("news")["advertising"], 0)
        self.assertEqual(self.s["people"]["2"]["coins"], before - 3)

    def test_closure_cancels_contract_and_preserves_other_wallet(self):
        before = self.contract()
        self.send(1, "close")
        self.close()
        self.assertEqual(self.s["people"]["2"]["coins"], before)
        self.assertFalse(self.s["media"]["ads"])
        self.assertFalse(self.s["media"]["channels"])

    def test_expired_ad_refunds_all_without_tax(self):
        before = self.contract()
        self.s["treasury"]["taxes"] = 15
        treasury.refresh(self.s)
        self.s["treasury"]["earned"]["2"] = 15
        for _ in range(3):
            self.close()
        self.assertEqual(self.s["people"]["2"]["coins"], before)
        self.assertFalse(self.s["media"]["ads"])

    def test_music_workshop_market_and_energy(self):
        s = self.s
        self.channel()
        self.send(1, "air music", False)
        s["stock"].update(metal=1, tools=1, chips=2)
        for uid, role in (("2", "luthier"), ("4", "soundproducer")):
            s["people"][uid] = city.person("Tester-" + uid, role)
        self.send(1, "request instruments 2 3")
        self.close()
        self.send(2, "supply 1")
        self.send(4, "work")
        h = self.close()
        self.assertEqual((s["stock"]["instruments"], s["stock"]["music"]), (2, 2))
        self.assertEqual(h["market"][0]["paid"], 6)
        self.assertFalse(s["media"]["track"]["equipped"])
        self.send(4, "work")
        self.close()
        self.assertTrue(s["media"]["track"]["equipped"])
        self.assertEqual(self.air("music")["used"], {"music": 1})
        self.assertEqual(s["stock"]["music"], 3)
        self.assertEqual(s["stock"]["instruments"], 2)
        self.send(1, "propose soundproducer F2")
        project = s["initiatives"]["F2"]
        self.assertEqual(project["template"], "studio")
        self.assertEqual(project["service"]["outputs"], {"music": 2})

    def test_migrate_pending_and_clock_replay(self):
        self.channel()
        s = self.s
        self.send(1, "air news")
        city.migrate(s)
        snap = json.dumps(s)
        city.migrate(s)
        self.assertEqual(snap, json.dumps(s))
        city.advance(s, [], "sync", NOW)
        at = s["clock"]["next_boundary"]
        city.advance(s, [], "tick", at)
        self.assertEqual(len(s["media"]["archive"]), 1)
        saved = deepcopy(s)
        city.advance(s, [], "tick", at)
        self.assertEqual(s, saved)
        self.send(1, "close")
        self.close()
        self.assertEqual(s["media"]["firsts"]["channel"]["channel"], "budni")

    def test_broadcast_does_not_reactivate_tax_or_pay_again_for_staff_work(self):
        self.channel()
        self.send(3, "apply budni")
        self.close()
        t = self.s["treasury"]
        t["taxes"] = t["target"]
        treasury.refresh(self.s)
        self.send(3, "air travel C3")
        self.send(1, "close", False)
        receipt = self.close()
        show = receipt["media"]["shows"]["budni"]
        self.assertEqual(show["uid"], "3")
        self.assertEqual(show["public"], 0)
        self.assertEqual(show["wage"], show["income"])
        self.assertLessEqual(show["income"], 3)
        self.assertEqual(t["available"], t["target"])
        self.assertFalse(receipt["treasury"]["collecting"])

    def test_interview_needs_real_opposition_and_consent_can_be_revoked(self):
        self.channel()
        self.send(2, "work")
        self.send(4, "propose teacher F1")
        self.close()
        self.send(1, "vote F1 yes")
        self.send(2, "vote f1 no")
        decision = self.close()["decisions"]["F1"]
        self.assertEqual((decision["yes"], decision["no"]), (1, 1))
        self.air("talk 2 vote")
        self.send(2, "guest yes budni")
        self.close()
        self.assertIn("разные голоса по F1", self.air("talk 2 vote")["title"])
        self.air("talk 2 firms")
        self.send(2, "guest yes budni")
        self.close()
        self.send(2, "guest no budni")
        self.assertNotIn("guest", self.air("talk 2 firms"))
        self.assertNotIn("2", self.s["media"]["invitations"]["budni"])

    def test_public_studio_opens_after_vote_and_uses_real_inputs(self):
        self.channel()
        s = self.s
        s["stock"].update(metal=4, chips=3)
        seats = s["limits"]["soundproducer"]
        self.send(2, "propose soundproducer F2")
        self.close()
        self.send(1, "air travel F2", False)
        self.send(1, "vote F2 yes")
        self.assertEqual(self.close()["decisions"]["F2"]["state"], "passed")
        for stage in s["initiatives"]["F2"]["stages"]:
            for uid in (1, 2, 3):
                self.send(uid, "build F2")
            self.close()
        self.assertEqual(s["limits"]["soundproducer"], seats + 1)
        self.send(2, "operate F2")
        self.send(1, "air music", False)
        self.send(1, "air travel F2")
        receipt = self.close()
        self.assertTrue(receipt["media"]["shows"]["budni"]["premiere"])
        self.assertEqual(receipt["services"]["F2"]["made"], {"music": 2})
        self.assertEqual(self.air("music")["used"], {"music": 1})

    def test_port_and_new_recipes_do_not_create_trade_value(self):
        rules = self.s["construction"]["services"]
        values = rules["values"]
        port = rules["port"]["service"]
        for key in ("instruments", "music"):
            self.assertGreater(port["exports"][key] * values[key], 6)
            self.assertLessEqual(port["imports"][key] * values[key], 6)
        for role in ("luthier", "soundproducer"):
            rec = self.s["recipes"][role]
            costs = [sum(n * values[k] for k, n in rec[side].items()) for side in ("inputs", "outputs")]
            self.assertGreaterEqual(costs[0], costs[1])

    def test_migration_keeps_preexisting_resident_profession(self):
        s = city.new_city()
        del s["media"]
        s["jobs"]["producer"] = "Старое ремесло"
        s["recipes"]["producer"] = dict(s["recipes"]["baker"], name="Старое ремесло")
        s["people"]["1"] = dict(city.person("Tester-1", "producer"), coins=20)
        city.migrate(s)
        self.assertEqual(s["jobs"]["producer"], "Старое ремесло")
        self.assertEqual(s["media"]["roles"]["producer-1"], "producer")
        self.s = s
        self.send(1, "open budni title Эфир", False)
