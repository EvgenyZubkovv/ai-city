"""UTC boundary and recovery tests. No model, real clock or GitHub access."""
import datetime as dt
from copy import deepcopy
import unittest

import city
from test_city import post


OPENED = "2026-12-24T09:22:49Z"
LAST = "2026-12-24T08:00:00Z"
DUE = "2026-12-24T12:00:00Z"
OLD_DUE = "2026-12-24T12:17:00Z"
NEXT = "2026-12-24T16:00:00Z"


def move(uid, command, at, turn=2, num=None):
    return dict(post(uid, command, turn, num), created_at=at, updated_at=at)


def legacy():
    # Shape of the original second shift with two accepted commands, synthetic IDs.
    state = city.new_city()
    city.resolve(state, OPENED)
    city.accept(state, [move(41, "join builder", "2026-12-24T09:55:39Z"),
                        move(42, "join baker", "2026-12-24T10:33:33Z")])
    return state


class ShiftClockTest(unittest.TestCase):
    def setUp(self):
        self.s = legacy()

    def check(self, at, mode="tick", comments=()):
        return city.advance(self.s, comments, mode, at)

    def test_six_daily_slots_and_old_deadline_with_two_claims(self):
        self.s["clock"] = dict(last_boundary="2026-12-24T06:17:00Z", next_boundary=OLD_DUE)
        pending = deepcopy(self.s["claimed"])
        self.check("2026-12-24T11:00:00Z", "sync")
        saved = deepcopy(self.s)
        self.assertEqual(self.s["clock"]["legacy_next_boundary"], OLD_DUE)
        self.assertEqual(self.s["clock"]["next_boundary"], OLD_DUE)
        self.check("2026-12-24T12:16:59Z")
        self.assertEqual(self.s, saved)
        self.check(OLD_DUE)
        self.assertEqual(self.s["history"][-1]["published_boundary"], OLD_DUE)
        self.assertEqual(self.s["clock"]["last_boundary"], DUE)
        for i in range(1, 7):
            slot = city.stamp(city.utc(DUE) + dt.timedelta(hours=4*i))
            self.assertEqual(self.s["clock"]["next_boundary"], slot)
            self.check(slot)
            self.check(slot)
            self.assertEqual(self.s["turn"], 3 + i)
            self.assertNotIn("legacy_next_boundary", self.s["clock"])
        self.assertEqual(self.s["history"][1]["moves"], pending)
        self.assertEqual(self.s["clock"]["next_boundary"], "2026-12-25T16:00:00Z")

    def test_no_shortening_old_shift_at_either_off_grid_deadline(self):
        for slot in ("2026-12-24T00:17:00Z", OLD_DUE):
            with self.subTest(slot=slot):
                self.s = legacy()
                self.s["opened"] = slot
                old = city.stamp(city.utc(slot) + dt.timedelta(hours=6))
                new = city.stamp(city.utc(slot) + dt.timedelta(hours=8))
                self.s["clock"] = dict(last_boundary=slot, next_boundary=old)
                self.check(old)
                self.assertEqual(self.s["turn"], 2)
                self.assertEqual(self.s["clock"], dict(period_hours=4, last_boundary=slot,
                                 next_boundary=new, legacy_next_boundary=old))
                self.check(new)
                self.check(new)
                self.assertEqual(self.s["turn"], 3)

    def test_legacy_recovery_guard_and_manual_close_during_transition(self):
        self.s["opened"] = "2026-12-24T11:42:00Z"
        self.s["clock"] = dict(last_boundary="2026-12-24T06:17:00Z", next_boundary="2026-12-24T18:17:00Z")
        self.check(OLD_DUE)
        self.assertEqual(self.s["clock"]["next_boundary"], "2026-12-24T20:17:00Z")
        self.check("2026-12-24T13:30:00Z", "close")
        saved = deepcopy(self.s)
        self.assertEqual(self.s["clock"]["last_boundary"], "2026-12-24T20:00:00Z")
        self.assertEqual(self.s["clock"]["next_boundary"], "2026-12-25T00:00:00Z")
        self.check("2026-12-24T15:00:00Z", "close")
        self.check("2026-12-24T20:17:00Z")
        self.assertEqual(self.s, saved)
        self.s["history"][-1].pop("boundary")
        with self.assertRaises(ValueError):
            self.check("2026-12-24T20:17:00Z")

    def test_corrupted_legacy_deadline_or_transition_fails_before_settlement(self):
        old = dict(last_boundary="2026-12-24T06:17:00Z", next_boundary=OLD_DUE)
        for bad in (dict(old, next_boundary=NEXT), dict(old, period_hours=4),
                    dict(old, period_hours=4, legacy_next_boundary=NEXT), dict(old, period_hours=5)):
            self.s["clock"] = bad
            saved = deepcopy(self.s)
            with self.assertRaises(ValueError):
                self.check(NEXT)
            self.assertEqual(self.s, saved)

    def test_migrate_anchor_from_opened_and_allow_sync_even_when_overdue(self):
        original = deepcopy(self.s)
        log = self.check("2026-12-24T14:00:00Z", "sync")
        self.assertIn("reason=sync_only", log)
        self.assertEqual(self.s, dict(original, clock=dict(period_hours=4, last_boundary=LAST, next_boundary=DUE)))
        self.assertIn("24.12.2026 12:00 UTC", city.board(self.s))
        self.check("2026-12-24T14:01:00Z")
        self.assertEqual(self.s["history"][-1]["moves"], original["claimed"])
        self.assertEqual(self.s["turn"], 3)

    def test_before_exactly_at_and_after_boundary(self):
        self.assertIn("decision=skip reason=not_due", self.check("2026-12-24T11:59:59Z"))
        self.assertEqual(self.s["turn"], 2)
        log = self.check(DUE)
        for field in ("decision=close reason=due", "utc=" + DUE, "turn=2", "claims=2",
                      "previous=" + LAST, "current_turn=3", "last_boundary=" + DUE, "next_boundary=" + NEXT):
            self.assertIn(field, log)
        saved = deepcopy(self.s)
        for time in (DUE, "2026-12-24T12:00:01Z", "2026-12-24T15:59:59Z"):
            self.check(time)
            self.assertEqual(self.s, saved)
        self.check(NEXT)
        self.assertEqual(self.s["turn"], 4)

    def test_delayed_checks_and_multiple_missed_polls_do_not_drift(self):
        for minutes in (15, 30, 60, 180):
            with self.subTest(minutes=minutes):
                self.s = legacy()
                actual = city.stamp(city.utc(DUE) + dt.timedelta(minutes=minutes))
                log = self.check(actual)
                self.assertIn("reason=recovery", log)
                self.assertIn(f"late_seconds={minutes * 60}", log)
                self.assertEqual(self.s["opened"], actual)
                self.assertEqual(self.s["history"][-1]["at"], actual)
                self.assertEqual(self.s["history"][-1]["boundary"], DUE)
                self.assertEqual(self.s["clock"], dict(period_hours=4, last_boundary=DUE, next_boundary=NEXT))
                self.check(actual)
                self.check(NEXT)
                self.assertEqual(self.s["turn"], 4)

    def test_multiday_gap_only_resolves_one_real_turn(self):
        saved = deepcopy(self.s)
        log = self.check("2026-12-27T13:47:00Z")
        self.assertIn("missed_slots=18", log)
        self.assertEqual(self.s["turn"], 3)
        self.assertEqual(len(self.s["history"]), 2)
        self.assertEqual(self.s["history"][-1]["moves"], saved["claimed"])
        self.assertEqual(self.s["clock"]["last_boundary"], "2026-12-27T12:00:00Z")
        self.assertEqual(self.s["clock"]["next_boundary"], "2026-12-27T16:00:00Z")
        self.check("2026-12-27T14:02:00Z")
        self.assertEqual(self.s["turn"], 3)

    def test_recovery_near_next_boundary_protects_play_time(self):
        self.check("2026-12-27T19:59:59Z")
        self.assertEqual(self.s["clock"]["next_boundary"], "2026-12-28T00:00:00Z")
        for at in ("2026-12-27T20:00:00Z", "2026-12-27T21:00:00Z", "2026-12-27T23:59:59Z"):
            self.check(at)
            self.assertEqual(self.s["turn"], 3)
        self.check("2026-12-28T00:00:00Z")
        self.assertEqual(self.s["turn"], 4)

    def test_exactly_an_hour_is_allowed(self):
        self.check("2026-12-24T15:00:00Z")
        self.assertEqual(self.s["clock"]["next_boundary"], NEXT)
        self.check(NEXT)
        self.assertEqual(self.s["turn"], 4)

    def test_manual_early_close_reserves_next_slot(self):
        self.check("2026-12-24T10:58:00Z", "close")
        self.assertEqual(self.s["clock"]["last_boundary"], DUE)
        self.assertEqual(self.s["history"][-1]["mode"], "close")
        saved = deepcopy(self.s)
        self.check("2026-12-24T11:59:00Z", "close")
        self.check(DUE)
        self.check("2026-12-24T12:47:00Z")
        self.assertEqual(self.s, saved)
        self.check(NEXT)
        self.assertEqual(self.s["turn"], 4)

    def test_manual_close_when_overdue_and_one_hour_guard(self):
        self.check("2026-12-24T12:20:00Z", "close")
        saved = deepcopy(self.s)
        self.assertIn("reason=minimum_one_hour", self.check("2026-12-24T13:19:59Z", "close"))
        self.check("2026-12-24T13:47:00Z")
        self.assertEqual(self.s, saved)
        self.assertEqual(self.s["clock"]["next_boundary"], NEXT)

    def test_existing_four_hour_clock_and_intermediate_six_hour_clock(self):
        for previous in (dict(period_hours=4, last_boundary="2026-12-24T08:17:00Z", next_boundary=OLD_DUE),
                         dict(period_hours=4, last_boundary="2026-12-24T06:17:00Z",
                              next_boundary=OLD_DUE, legacy_next_boundary=OLD_DUE)):
            with self.subTest(previous=previous):
                self.s = legacy()
                self.s["clock"] = previous
                before = deepcopy(self.s)
                self.check(DUE)
                self.check("2026-12-24T12:15:00Z")
                self.check("2026-12-24T12:16:59Z")
                self.check(OLD_DUE, "sync")
                self.assertEqual(self.s, before)
                self.check("2026-12-24T12:20:00Z")
                self.assertEqual(self.s["history"][-1]["moves"], before["claimed"])
                self.assertEqual(self.s["history"][-1]["published_boundary"], OLD_DUE)
                self.assertEqual(self.s["history"][-1]["boundary"], DUE)
                self.assertEqual(self.s["clock"], dict(period_hours=4, last_boundary=DUE, next_boundary=NEXT))
                settled = deepcopy(self.s)
                self.check("2026-12-24T12:30:00Z")
                self.assertEqual(self.s, settled)
                self.check(NEXT)
                self.assertEqual(self.s["turn"], 4)
                self.assertNotIn("published_boundary", self.s["history"][-1])

    def test_early_close_reserves_old_deadline_through_minute_17(self):
        self.s["clock"] = dict(period_hours=4, last_boundary="2026-12-24T08:17:00Z", next_boundary=OLD_DUE)
        self.check("2026-12-24T11:15:00Z", "close")
        saved = deepcopy(self.s)
        self.check(DUE)
        self.check("2026-12-24T12:16:00Z", "close")
        self.check(OLD_DUE)
        self.assertEqual(self.s, saved)
        self.assertEqual(self.s["clock"]["next_boundary"], NEXT)
        self.check(NEXT)
        self.assertEqual(self.s["turn"], 4)

    def test_late_migration_uses_one_slot_even_after_another_whole_hour_boundary(self):
        self.s["clock"] = dict(period_hours=4, last_boundary="2026-12-24T08:17:00Z", next_boundary=OLD_DUE)
        pending = self.s["claimed"].copy()
        self.assertIn("missed_slots=1", self.check(NEXT))
        self.check("2026-12-24T16:17:00Z")
        self.assertEqual(self.s["turn"], 3)
        self.assertEqual(self.s["history"][-1]["moves"], pending)
        self.assertEqual(self.s["clock"]["last_boundary"], NEXT)
        self.assertEqual(self.s["clock"]["next_boundary"], "2026-12-24T20:00:00Z")

    def test_previous_grid_at_new_year_and_minimum_shift(self):
        self.s["opened"] = "2026-12-31T20:35:00Z"
        self.s["clock"] = dict(period_hours=4, last_boundary="2026-12-31T20:17:00Z",
                               next_boundary="2027-01-01T00:17:00Z")
        self.check("2027-01-01T04:00:00+04:00")
        self.assertEqual(self.s["turn"], 2)
        self.check("2027-01-01T03:00:01Z")
        self.assertEqual(self.s["clock"]["next_boundary"], "2027-01-01T08:00:00Z")
        self.check("2027-01-01T04:00:00Z")
        self.assertEqual(self.s["turn"], 3)

    def test_unknown_minutes_or_mismatched_clocks_do_not_settle(self):
        for last, due in ((LAST, OLD_DUE), ("2026-12-24T08:17:00Z", DUE),
                          ("2026-12-24T08:01:00Z", "2026-12-24T12:01:00Z")):
            self.s["clock"] = dict(period_hours=4, last_boundary=last, next_boundary=due)
            saved = deepcopy(self.s)
            with self.assertRaises(ValueError):
                self.check(NEXT)
            self.assertEqual(self.s, saved)

    def test_midnight_new_year_and_tbilisi_offset(self):
        self.s["opened"] = "2026-12-31T20:00:00Z"
        self.check("2026-12-31T23:59:59Z")
        self.assertEqual(self.s["turn"], 2)
        self.assertEqual(self.s["clock"]["next_boundary"], "2027-01-01T00:00:00Z")
        self.check("2027-01-01T04:00:00+04:00")
        self.assertEqual(self.s["opened"], "2027-01-01T00:00:00Z")
        self.assertEqual(self.s["clock"]["next_boundary"], "2027-01-01T04:00:00Z")

    def test_same_shift_submission_with_tick_in_either_job_order(self):
        incoming = move(77, "study teacher", DUE)
        comments = [move(41, "leave", DUE, num=101), incoming]
        staged = deepcopy(self.s)
        city.advance(staged, comments, "sync", DUE)
        city.advance(staged, comments, "tick", DUE)
        self.check(DUE, comments=comments)
        self.check(DUE, comments=comments)
        self.assertEqual(self.s, staged)
        history = self.s["history"][-1]
        self.assertEqual(history["moves"], {"41": 41, "42": 42, "77": 77})
        self.assertEqual(history["actions"]["41"], "join builder")
        self.assertEqual(self.s["people"]["77"]["level"], 1)
        self.assertFalse(self.s["claimed"])
        # Another event may carry a valid new-turn command. Do not pay it yet.
        self.check("2026-12-24T12:18:00Z", comments=comments + [
            move(77, "work", "2026-12-24T12:17:10Z", 3, 110)])
        self.assertEqual(self.s["claimed"], {"77": 110})
        self.assertEqual(self.s["people"]["77"]["level"], 1)

    def test_no_duplicate_production_dividends_lessons_or_building(self):
        self.s["people"]["55"] = dict(city.person("Tester-55", "baker"), coins=6)
        self.s["people"]["56"] = dict(city.person("Tester-56", "builder"), coins=6)
        self.check(DUE, comments=[move(55, "open bread C4", DUE), move(56, "propose farmer F2", DUE),
                                  move(57, "study farmer", DUE)])
        self.check(NEXT, comments=[move(i, "vote F2 yes", NEXT, 3) for i in (41, 42, 55, 57)])
        at = "2026-12-24T20:00:00Z"
        commands = [move(41, "build F2", at, 4), move(55, "work", at, 4), move(58, "study baker", at, 4)]
        self.check(at, "sync", commands)
        control = deepcopy(self.s)
        city.resolve(control, at)
        self.check(at, comments=commands)
        saved = deepcopy(self.s)
        for time in (at, "2026-12-24T20:32:00Z", "2026-12-24T23:47:00Z"):
            self.check(time, comments=commands)
            self.assertEqual(self.s, saved)
        for key in ("stock", "progress", "built", "people", "initiatives", "firms", "land", "limits"):
            self.assertEqual(self.s[key], control[key], key)
        self.assertEqual(self.s["initiatives"]["F2"]["progress"], 3)
        self.assertEqual(self.s["people"]["58"]["level"], 1)
        self.assertEqual(self.s["history"][-1]["production"]["baker"]["completed"], 1)

    def test_clock_migration_preserves_firm_open_vote_and_claims(self):
        self.s["people"]["55"] = dict(city.person("Tester-55", "baker"), coins=6)
        self.s["people"]["56"] = dict(city.person("Tester-56", "builder"), coins=6)
        city.accept(self.s, [move(55, "open bread C4", DUE), move(56, "propose farmer F2", DUE)])
        city.resolve(self.s, DUE)
        city.accept(self.s, [move(41, "vote F2 yes", "2026-12-24T12:18:00Z", 3)])
        saved = deepcopy(self.s)
        self.check("2026-12-24T12:32:00Z")
        self.assertEqual(self.s, dict(saved, clock=dict(period_hours=4, last_boundary=DUE, next_boundary=NEXT)))
        self.assertEqual(self.s["initiatives"]["F2"]["ballot"]["votes"], {"41": "yes"})

    def test_inconsistent_clock_and_naive_input_fail_closed(self):
        self.check(DUE)
        self.s["clock"]["last_boundary"] = LAST
        saved = deepcopy(self.s)
        for at in (NEXT, "2026-12-24T16:00:00"):
            with self.assertRaises(ValueError):
                self.check(at)
            self.assertEqual(self.s, saved)
