"""Seasons, winter heat, snowdrifts and the stoker profession."""
from copy import deepcopy
import unittest
from unittest.mock import patch

import city
import climate
import rulebook
from test_city import post

NOW = "2026-01-01T10:00:00Z"


def at(s, turn):
    s["turn"] = turn
    climate.configure(s)
    return s


class CalendarTests(unittest.TestCase):
    def test_four_seasons_of_exactly_thirty_shifts(self):
        self.assertEqual([climate.season(t) for t in (1, 30, 31, 60, 61, 90, 91, 120, 121)],
                         ["spring", "spring", "summer", "summer", "autumn", "autumn",
                          "winter", "winter", "spring"])
        for turn in range(1, 4000):
            index = (turn - 1) // 30
            self.assertEqual(climate.season(turn), climate.SEASONS[index % 4])
            self.assertEqual(climate.season_day(turn), (turn - 1) % 30 + 1)
            self.assertEqual(climate.turns_left(turn), 31 - climate.season_day(turn))
            if turn > 1 and climate.season_day(turn) == 1:
                self.assertEqual(climate.season(turn - 1), climate.SEASONS[(index - 1) % 4])
            if climate.season_day(turn) == 30:
                self.assertEqual(climate.season(turn + 1), climate.SEASONS[(index + 1) % 4])

    def test_weather_changes_within_every_season(self):
        expected = {"spring": {"clear", "rain"}, "summer": {"clear", "rain"},
                    "autumn": {"clear", "rain"}, "winter": {"frost", "snow", "blizzard"}}
        for offset, season in enumerate(climate.SEASONS):
            turns = list(range(offset * 30 + 1, offset * 30 + 31))
            rows = [(climate.weather_at(t), climate.temperature_at(t)) for t in turns]
            self.assertEqual({w for w, _ in rows}, expected[season])
            self.assertGreater(len({w for i, (w, _) in enumerate(rows) if i == 0 or w != rows[i - 1][0]}), 1,
                               "the forecast must visibly change during a season")
            self.assertEqual(rows, [(climate.weather_at(t), climate.temperature_at(t)) for t in turns],
                             "forecast is deterministic")
            if season == "winter":
                self.assertTrue(all(t < 0 for _, t in rows))
            elif season == "summer":
                self.assertTrue(all(t > 10 for _, t in rows))

    def test_old_snapshot_gets_climate_without_losing_saved_data(self):
        s = city.new_city()
        expected = deepcopy(s)
        del expected["climate"]
        del s["climate"]
        city.migrate(s)
        self.assertEqual({k: s[k] for k in s if k != "climate"}, expected)
        self.assertEqual(s["climate"]["season"], "spring")
        once = deepcopy(s)
        city.migrate(s)
        self.assertEqual(s, once)
        self.assertEqual(rulebook.read(s)["id"], rulebook.CURRENT)
        self.assertIn("clear", rulebook.commands(s["future"]["rules"], {}))

    def test_clear_plans_are_valid_under_snow(self):
        s = city.new_city()
        at(s, 92)
        s["climate"]["snow_depth"] = 4
        import planning
        self.assertTrue(planning.valid(s, "clear"))
        s["climate"]["snow_depth"] = 0
        at(s, 31)
        self.assertFalse(planning.valid(s, "clear"))


class SnowTests(unittest.TestCase):
    def empty(self, turn, depth=0):
        s = dict(turn=turn, people={}, climate=dict(version=1, snow_depth=depth))
        climate.configure(s)
        return s

    def next(self, s, manual=0):
        report = climate.advance(s, manual)
        s["turn"] += 1
        return report

    def test_snow_falls_grows_in_a_blizzard_and_persists_in_frost(self):
        s = self.empty(92)
        self.assertEqual(s["climate"]["weather"], "snow")
        first = self.next(s)
        self.assertGreaterEqual(first["snowfall"], 6)
        self.assertLessEqual(first["snowfall"], 9)
        self.assertEqual(first["snow_after"], first["snowfall"])
        after_snow = s["climate"]["snow_depth"]
        frost = self.next(s)
        self.assertEqual(frost["weather"], "frost")
        self.assertEqual(frost["snowfall"], 0)
        self.assertEqual(frost["melted"], 0)
        self.assertEqual(frost["snow_after"], after_snow)
        self.assertEqual(s["climate"]["season"], "winter")
        self.assertEqual(s["climate"]["turn"], 94)

        blizzard = self.empty(94, 5)
        report = self.next(blizzard)
        self.assertEqual(report["weather"], "blizzard")
        self.assertGreaterEqual(report["snowfall"], 14)
        self.assertLessEqual(report["snowfall"], 18)
        self.assertEqual(report["snow_after"], 5 + report["snowfall"])

    def test_nobody_clears_for_free_and_local_residents_help_during_snowfall(self):
        control = self.empty(94, 8)
        alone = self.next(control)
        self.assertEqual(alone["local_cleared"], 0)
        self.assertLessEqual(alone["snow_after"], climate.SNOW_LIMIT)

        helped = self.empty(94, 8)
        helped["people"] = {"a": dict(local=True, level=2), "b": dict(local=True, level=2),
                            "c": dict(local=True, level=1), "d": dict(local=False, level=2)}
        report = self.next(helped)
        self.assertEqual(report["local_cleared"], 2)
        self.assertEqual(report["snow_after"], alone["snow_after"] - 2)

    def test_manual_clear_adds_to_community_work_and_is_capped_by_snow(self):
        s = self.empty(94, 25)
        s["people"] = {"a": dict(local=True, level=2)}
        report = self.next(s, manual=1000)
        self.assertGreaterEqual(report["snowfall"], 14)
        self.assertEqual(report["resident_cleared"], 25 + report["snowfall"] - 1)
        self.assertEqual(report["local_cleared"], 1)
        self.assertEqual(report["snow_after"], 0)

    def test_thaw_is_gradual_and_rain_helps(self):
        s = self.empty(121, 30)
        self.assertEqual(s["climate"]["season"], "spring")
        clear = self.next(s)
        self.assertGreater(clear["melted"], 0)
        self.assertGreater(clear["snow_after"], 0, "a 30 cm pack does not vanish in one clear shift")
        self.assertLess(clear["snow_after"], 30)

        rain = self.empty(122, 30)
        rainy = self.next(rain)
        self.assertEqual(rainy["weather"], "rain")
        normal_melt = max(0, round(max(0, rainy["temperature"]) * .55))
        self.assertEqual(rainy["melted"], normal_melt + 3)
        self.assertLess(rainy["snow_after"], clear["snow_after"])

        s = self.empty(93, 12)
        frozen = self.next(s)
        self.assertEqual(frozen["melted"], 0)
        self.assertEqual(frozen["snow_after"], 12)

    def test_clear_weather_with_old_snow_is_reported_as_drifts_not_snowfall(self):
        s = city.new_city()
        at(s, 121)
        s["climate"]["snow_depth"] = 30
        s["stock"].update(food=100, energy=100)
        city.resolve(s, NOW)
        rows = [row["text"] for row in s["news"] if row["turn"] == 121]
        self.assertTrue(any("Сугробы" in text for text in rows), rows)
        self.assertFalse(any("Снегопад" in text for text in rows), rows)

    def test_blizzard_cap_is_explained_and_never_hidden_in_the_message(self):
        s = city.new_city()
        at(s, 94)
        s["climate"]["snow_depth"] = climate.SNOW_LIMIT - 1
        s["stock"].update(food=100, energy=100)
        city.resolve(s, NOW)
        report = s["history"][-1]["climate"]
        self.assertEqual((report["snowfall"], report["snow_added"], report["snow_capped"]),
                         (17, 1, 16))
        rows = [row["text"] for row in s["news"] if row["turn"] == 94]
        self.assertTrue(any("Метель" in text and "не поместилось" in text for text in rows), rows)
        self.assertTrue(all("Снегопад" not in text for text in rows), rows)


class HeatingTests(unittest.TestCase):
    def test_extra_heating_formula(self):
        active = 9
        c = dict(season="winter", weather="frost")
        self.assertEqual(climate.heating_need(active, c), 2)
        c["weather"] = "snow"
        self.assertEqual(climate.heating_need(active, c), 3)
        c["weather"] = "blizzard"
        self.assertEqual(climate.heating_need(active, c), 6)
        self.assertEqual(climate.heating_need(0, c), 0)
        self.assertEqual(climate.heating_need(active, dict(season="summer", weather="clear")), 0)

    def test_winter_cold_is_recorded_when_energy_runs_out(self):
        s = city.new_city()
        at(s, 94)
        s["people"] = {
            str(i): city.person(f"Teacher-{i}", "teacher", local=False, level=2, staff=True)
            for i in (1, 2, 3)
        }
        for person in s["people"].values():
            person.update(action="work", last=94)
        s["stock"].update(energy=2, wood=0, food=100)
        city.resolve(s, NOW)
        report = s["history"][-1]["climate"]
        # Three households in a blizzard need 2 extra units; one unit remains
        # after the ordinary allocation, so 1/2 of the homes are short.
        self.assertEqual((report["heating_need"], report["heating_supplied"],
                          report["heating_shortfall"], report["cold_homes"]), (2, 1, 1, 2))
        self.assertEqual(report["heating_supplied"] + report["cold_homes"] > 0, True)
        self.assertTrue(any("Отопление" in row["text"] for row in s["news"]))
        self.assertEqual(s["climate"]["turn"], 95)
        self.assertEqual(s["climate"]["season"], "winter")

    def test_summer_spends_no_heating_energy(self):
        s = city.new_city()
        at(s, 31)
        s["stock"].update(energy=0, food=100)
        city.resolve(s, NOW)
        report = s["history"][-1]["climate"]
        self.assertEqual((report["heating_need"], report["heating_supplied"], report["cold_homes"]), (0, 0, 0))
        self.assertGreater(s["stock"]["energy"], 0)

    def test_forecast_counts_heating_energy_and_warns_about_shortage(self):
        s = city.new_city()
        at(s, 94)
        s["people"] = {
            str(i): city.person(f"Teacher-{i}", "teacher", local=False, level=2, staff=True)
            for i in (1, 2, 3)
        }
        for person in s["people"].values():
            person.update(action="work", last=94)
        s["stock"].update(energy=2, wood=0, food=100)
        view = city.forecast(s)["current"]
        self.assertIn("energy", view["risks"])
        self.assertEqual(view["demand"]["energy"], 3)
        self.assertEqual(view["climate"]["heating_need"], 2)
        self.assertEqual(view["climate"]["heating_available"], 1)
        self.assertEqual(view["climate"]["heating_shortfall"], 1)
        self.assertEqual(view["climate"]["cold_homes"], 2)

    def test_resident_learns_stoker_and_heats_houses_with_wood(self):
        s = city.new_city()
        at(s, 92)
        s["people"]["1"] = city.person("Tester", "", local=False, level=0, staff=False)
        s["stock"].update(wood=20, energy=20, food=100)
        city.accept(s, [post(1, "study stoker", 92)])
        self.assertEqual(s["people"]["1"]["role"], "stoker")
        city.resolve(s, NOW)
        self.assertEqual(s["people"]["1"]["level"], 1)
        city.accept(s, [post(1, "work", 93)])
        city.resolve(s, NOW)
        self.assertEqual((s["people"]["1"]["level"], s["people"]["1"]["skills"]), (2, ["stoker"]))
        city.accept(s, [post(1, "join stoker", 94)])
        self.assertTrue(s["people"]["1"]["staff"])
        city.resolve(s, NOW)
        row = s["history"][-1]["production"]["stoker"]
        self.assertEqual(row["completed"], 1)
        self.assertEqual(row["used"], {"wood": 2})
        self.assertEqual(row["made"], {"energy": 5})
        self.assertEqual(s["jobs"]["stoker"], "Истопник")
        self.assertEqual(s["workplaces"]["roles"]["stoker"]["site"], "camp-industry")

    def test_blizzard_slows_gathering_and_construction(self):
        summer = city.new_city()
        at(summer, 31)
        city.resolve(summer, NOW)
        self.assertTrue(any("урожай +7" in row["text"] for row in summer["news"]))
        self.assertTrue(any("улов +5" in row["text"] for row in summer["news"]))
        self.assertTrue(any("древесина +6" in row["text"] for row in summer["news"]))
        self.assertEqual(summer["progress"], 3)

        winter = city.new_city()
        at(winter, 94)
        self.assertEqual(winter["climate"]["weather"], "blizzard")
        self.assertEqual(winter["climate"]["snow_depth"], 0)
        city.resolve(winter, NOW)
        self.assertTrue(any("урожай +6" in row["text"] for row in winter["news"]))
        self.assertTrue(any("улов +4" in row["text"] for row in winter["news"]))
        self.assertTrue(any("древесина +5" in row["text"] for row in winter["news"]))
        self.assertEqual(winter["progress"], 2)
        self.assertEqual(winter["history"][-1]["climate"]["weather"], "blizzard")

    def test_explicit_clear_action_removes_more_snow_than_waiting(self):
        base = city.new_city()
        at(base, 92)
        base["climate"]["snow_depth"] = 30
        base["stock"].update(food=100, energy=100)
        base["people"]["1"] = city.person("Tester", "builder", local=False, level=2, staff=True)
        control = deepcopy(base)
        city.resolve(control, NOW)
        city.accept(base, [post(1, "clear", 92)])
        self.assertEqual(base["people"]["1"]["action"], "clear")
        city.resolve(base, NOW)
        report = base["history"][-1]["climate"]
        self.assertEqual(report["resident_cleared"], 16)
        self.assertEqual(base["history"][-1]["actions"]["1"], "clear")
        self.assertEqual(control["history"][-1]["climate"]["snow_after"] - report["snow_after"], 16)
        self.assertEqual(base["people"]["1"]["coins"], 1)
        self.assertTrue(any("расчистка улиц" in row["text"].lower() for row in base["news"]))
        self.assertEqual(base["progress"], control["progress"],
                         "clearing replaces only the clearer's own shift and does not add construction work")

    def test_leftover_spring_snow_still_slows_work_until_it_melts(self):
        s = city.new_city()
        at(s, 121)
        s["climate"]["snow_depth"] = 49
        s["stock"].update(food=100, energy=100)
        city.resolve(s, NOW)
        self.assertEqual(s["history"][-1]["climate"]["melted"] > 0, True)
        self.assertGreater(s["history"][-1]["climate"]["snow_after"], 20)
        self.assertTrue(any("урожай +6" in row["text"] for row in s["news"]))
        self.assertEqual(s["progress"], 2)

    def test_clear_cannot_claim_a_turn_without_snow(self):
        s = city.new_city()
        at(s, 31)
        s["people"]["1"] = city.person("Tester", "builder", local=False, level=2, staff=True)
        city.accept(s, [post(1, "clear", 31)])
        self.assertNotIn("1", s["claimed"])
        self.assertEqual(s["people"]["1"]["action"], "")
        self.assertIn("отклонена", s["news"][0]["text"])


class ClearContributionTests(unittest.TestCase):
    builder = dict(role="builder", staff=True, level=2)
    farmer = dict(role="farmer", staff=True, level=2)

    def empty(self, turn, depth=0, people=None):
        s = dict(turn=turn, people=people or {}, climate=dict(version=1, snow_depth=depth))
        climate.configure(s)
        return s

    def test_cap_reports_both_fresh_snow_and_the_lost_overflow(self):
        s = self.empty(94, climate.SNOW_LIMIT - 1)
        report = climate.advance(s)
        self.assertEqual(report["snowfall"], 17)
        self.assertEqual(report["snow_added"], 1)
        self.assertEqual(report["snow_capped"], 16)
        self.assertEqual(report["snow_after"], 120)

    def test_clearing_power_is_distributed_by_actual_contribution(self):
        s = self.empty(94, 10)
        report = climate.advance(s, clearers=[("b", self.builder), ("f", self.farmer)])
        self.assertEqual(report["snow_before"] + report["snow_added"]
                         - report["melted"] - report["local_cleared"]
                         - report["resident_cleared"], report["snow_after"])
        self.assertEqual(report["resident_cleared"], 27)
        self.assertEqual(sum(row["cleared"] for row in report["clearers"].values()), 27)
        self.assertLessEqual(report["clearers"]["b"]["cleared"], climate.clear_power(self.builder))
        self.assertLessEqual(report["clearers"]["f"]["cleared"], climate.clear_power(self.farmer))
        self.assertEqual(report["snow_after"], 0)

    def test_equal_clearers_alternate_the_remainder_deterministically(self):
        with patch("climate._fresh_snow", return_value=7):
            first = self.empty(94, 20)
            one = climate.advance(first, clearers=[("a", self.builder), ("b", self.builder)])
            second = self.empty(95, 20)
            two = climate.advance(second, clearers=[("a", self.builder), ("b", self.builder)])
        self.assertEqual(one["clearers"]["a"]["cleared"], 14)
        self.assertEqual(one["clearers"]["b"]["cleared"], 13)
        self.assertEqual(two["clearers"]["a"]["cleared"], 13)
        self.assertEqual(two["clearers"]["b"]["cleared"], 14)

    def test_no_snow_after_melt_and_community_work_means_no_contribution(self):
        s = self.empty(92, 0, {f"l{i}": dict(local=True, level=2) for i in range(6)})
        report = climate.advance(s, clearers=[("1", self.builder)])
        self.assertEqual(report["snowfall"], 6)
        self.assertEqual(report["local_cleared"], 6)
        self.assertEqual(report["resident_cleared"], 0)
        self.assertEqual(report["clearers"]["1"]["cleared"], 0)

        melted = self.empty(121, 1)
        report = climate.advance(melted, clearers=[("1", self.builder)])
        self.assertEqual(report["melted"], 1)
        self.assertEqual(report["resident_cleared"], 0)
        self.assertEqual(report["clearers"]["1"]["cleared"], 0)

    def test_city_pays_only_for_shovelled_snow(self):
        for turn, depth in ((92, 0), (121, 1)):
            with self.subTest(turn=turn, depth=depth):
                s = city.new_city()
                at(s, turn)
                s["climate"]["snow_depth"] = depth
                s["people"]["1"] = city.person("Tester", "builder", local=False, level=2, staff=True)
                s["stock"].update(food=100, energy=100)
                s["people"]["1"]["coins"] = 5
                before = s["people"]["1"].get("xp", 0)
                city.accept(s, [post(1, "clear", turn)])
                self.assertEqual(s["people"]["1"]["action"], "clear")
                city.resolve(s, NOW)
                report = s["history"][-1]["climate"]
                self.assertEqual(report["clearers"]["1"]["cleared"], 0)
                self.assertEqual(report["resident_cleared"], 0)
                self.assertEqual(s["people"]["1"]["coins"], 5)
                self.assertEqual(s["people"]["1"].get("xp", 0), before)
                self.assertIn("вклада не осталось", s["people"]["1"]["detail"])

    def test_clear_contribution_and_pay_are_visible_in_the_forecast(self):
        s = city.new_city()
        at(s, 92)
        s["climate"]["snow_depth"] = 30
        s["people"]["1"] = city.person("Tester", "builder", local=False, level=2, staff=True)
        s["stock"].update(food=100, energy=100)
        city.accept(s, [post(1, "clear", 92)])
        view = city.forecast(s)["current"]
        city.resolve(s, NOW)
        actual = s["history"][-1]["climate"]
        self.assertEqual(view["climate"]["clearers"], actual["clearers"])
        self.assertEqual(view["climate"]["resident_cleared"], actual["resident_cleared"])
        self.assertEqual(view["climate"]["snow_after"], actual["snow_after"])
        self.assertEqual(s["people"]["1"]["coins"], 1)

    def test_hungry_clearers_have_half_power_and_no_pay(self):
        s = city.new_city()
        at(s, 92)
        s["people"] = {"1": city.person("Tester", "builder", local=False, level=2, staff=True)}
        s["climate"]["snow_depth"] = 30
        s["stock"].update(food=0, energy=100)
        s["people"]["1"]["coins"] = 5
        city.accept(s, [post(1, "clear", 92)])
        city.resolve(s, NOW)
        report = s["history"][-1]["climate"]
        self.assertEqual(report["clearers"]["1"]["power"], 8)
        self.assertEqual(report["clearers"]["1"]["cleared"], 8)
        self.assertEqual(s["people"]["1"]["coins"], 5)
        self.assertIn("без оплаты", s["people"]["1"]["detail"])


class WarmTests(unittest.TestCase):
    def test_warm_spends_wood_for_heat_without_pay_or_extra_xp(self):
        s = city.new_city()
        at(s, 92)
        s["people"]["1"] = city.person("Warm", "producer", local=False, level=2, staff=True)
        s["stock"].update(wood=20, food=100, energy=100)
        s["people"]["1"]["coins"] = 5
        before = s["people"]["1"].get("xp", 0)
        city.accept(s, [post(1, "warm", 92)])
        city.resolve(s, NOW)
        report = s["history"][-1]["climate"]
        self.assertEqual((report["warming_wood"], report["heating_from_wood"]), (2, 3))
        self.assertEqual(report["heating_supplied"], report["heating_need"])
        self.assertEqual(s["people"]["1"]["coins"], 5)
        self.assertEqual(s["people"]["1"].get("xp", 0), before)
        self.assertIn("Обогрев домов", s["people"]["1"]["detail"])

    def test_warm_is_rejected_in_summer(self):
        s = city.new_city()
        at(s, 31)
        s["people"]["1"] = city.person("Warm", "producer", local=False, level=2, staff=True)
        city.accept(s, [post(1, "warm", 31)])
        self.assertNotIn("1", s["claimed"])

    def test_firm_owner_can_warm_without_closing_the_firm(self):
        s = city.new_city()
        at(s, 92)
        owner = city.person("Owner", "builder", local=False, level=2, staff=True)
        owner.update(coins=100, skills=["builder"])
        s["people"]["1"] = owner
        self.assertTrue(city.process(s, "1", "Owner", "open ownerfirm C4"))
        self.assertEqual(s["people"]["1"]["firm"], "ownerfirm")
        city.accept(s, [post(1, "warm", 92)])
        self.assertEqual(s["claimed"], {"1": 1})
        self.assertEqual(s["people"]["1"]["action"], "warm")
        self.assertEqual(s["people"]["1"]["firm"], "ownerfirm")

    def test_warm_is_capped_by_current_need(self):
        s = city.new_city()
        at(s, 92)
        s["people"] = {
            "1": city.person("Warm-1", "producer", local=False, level=2, staff=True),
            "2": city.person("Warm-2", "producer", local=False, level=2, staff=True),
        }
        s["stock"].update(wood=20, food=100, energy=100)
        city.accept(s, [post(1, "warm", 92), post(2, "warm", 92)])
        city.resolve(s, NOW)
        report = s["history"][-1]["climate"]
        self.assertEqual((report["warming_wood"], report["heating_from_wood"]), (2, 1))
        self.assertIn("Дома уже обеспечены теплом", s["people"]["2"]["detail"])

    def test_warm_without_wood_fails_cleanly(self):
        s = city.new_city()
        at(s, 92)
        s["people"] = {"1": city.person("Warm", "producer", local=False, level=2, staff=True)}
        s["stock"].update(wood=0, food=100, energy=0)
        city.accept(s, [post(1, "warm", 92)])
        city.resolve(s, NOW)
        report = s["history"][-1]["climate"]
        self.assertEqual(report["warming_wood"], 0)
        self.assertIn("нужно 2 древесины", s["people"]["1"]["detail"].lower())

    def test_warm_forecast_matches_actual_on_the_last_winter_shift(self):
        import planning
        s = city.new_city()
        at(s, 119)
        s["people"]["1"] = city.person("Warm", "builder", local=False, level=2, staff=True)
        s["stock"].update(food=100, wood=100, energy=100)
        city.accept(s, [post(1, "work /plan warm", 119)])
        next_view = city.forecast(s)["next"]
        self.assertEqual(next_view["turn"], 120)
        self.assertFalse(next_view["entries"]["1"].get("unavailable"))
        self.assertEqual((next_view["end"]["wood"], next_view["end"]["food"]), (101, 100))
        self.assertEqual(next_view["climate"]["warming_wood"], 2)

        city.resolve(s, NOW)
        current_view = city.forecast(s)["current"]
        self.assertEqual(current_view["turn"], 120)
        self.assertFalse(current_view["entries"]["1"].get("unavailable"))
        self.assertEqual(current_view["end"], next_view["end"])
        city.accept(s, [post(1, "warm", 120)])
        city.resolve(s, NOW)
        self.assertEqual(s["stock"], next_view["end"])
        self.assertTrue(planning.valid(s, "warm", turn=120))
        self.assertFalse(planning.valid(s, "warm", turn=121))

    def test_warm_forecast_targets_the_winter_boundaries_explicitly(self):
        import planning
        for turn, allowed in ((90, True), (119, True), (120, False)):
            s = city.new_city()
            at(s, turn)
            s["people"]["1"] = city.person("Warm", "builder", local=False, level=2, staff=True)
            s["stock"].update(food=100, wood=100, energy=100)
            self.assertEqual(planning.valid(s, "warm"), allowed, turn)
        winter = city.new_city()
        at(winter, 90)
        winter["people"]["1"] = city.person("Warm", "builder", local=False, level=2, staff=True)
        winter["stock"].update(food=100, wood=100, energy=100)
        city.accept(winter, [post(1, "work /plan warm", 90)])
        view = city.forecast(winter)["next"]
        self.assertEqual(view["turn"], 91)
        self.assertFalse(view["entries"]["1"].get("unavailable"))
        self.assertEqual(view["climate"]["warming_wood"], 2)
        spring = city.new_city()
        at(spring, 120)
        spring["people"]["1"] = city.person("Warm", "builder", local=False, level=2, staff=True)
        spring["planning"] = dict(current={}, next={"1": "warm"})
        row = city.forecast(spring)["next"]["entries"]["1"]
        self.assertTrue(row["unavailable"])
        self.assertIn("только зимой", row["reason"])


if __name__ == "__main__":
    unittest.main()
