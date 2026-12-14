"""provider_lookup and booking flows, driven through the real step files and the tool dispatcher.
The API is faked by path, so these run offline."""

import pytest

from agent import tools
from agent.session import Session
from api import client
from services.scheduling import normalize_phone

MAYA = {"patientId": "pat_1001", "firstName": "Maya", "lastName": "Chen", "dateOfBirth": "1985-04-12",
        "phone": "555-0101", "zipCode": "70112"}
AVERY_A = {**MAYA, "patientId": "pat_1003", "firstName": "Avery", "zipCode": "70115"}
AVERY_B = {**AVERY_A, "patientId": "pat_1004", "zipCode": "70116"}
SLOTS = [
    {"slotId": "slot_4001", "providerId": "prov_2001", "specialty": "primary_care", "location": "downtown",
     "startTime": "2026-12-21T09:00:00-05:00", "available": True},
    {"slotId": "slot_conflict_001", "providerId": "prov_2002", "specialty": "primary_care", "location": "downtown",
     "startTime": "2026-12-22T08:30:00-05:00", "available": True},
]
PROVIDERS = [
    {"providerId": "prov_2001", "name": "Dr. Elena Brooks", "specialty": "primary_care", "locations": ["downtown"],
     "modalities": ["in_person"]},
    {"providerId": "prov_2002", "name": "Dr. Marcus King", "specialty": "primary_care", "locations": ["downtown"],
     "modalities": ["in_person"]},
]


@pytest.fixture
def api(monkeypatch):
    """Fake API. Set api.routes[(method, path)] to a response dict; every call is recorded in api.calls."""
    class FakeApi:
        calls = []
        routes = {
            ("GET", "/providers"): {"success": True, "providers": PROVIDERS},
            ("GET", "/patients/search"): {"success": True, "matches": [MAYA]},
            ("GET", "/availability"): {"success": True, "slots": SLOTS},
            ("POST", "/handoffs"): {"success": True, "handoffId": "ho_1", "status": "queued"},
        }

    def request(method, path, params=None, body=None):
        FakeApi.calls.append({"method": method, "path": path, "params": params, "body": body})
        return FakeApi.routes[(method, path)]

    monkeypatch.setattr(client, "request", request)
    return FakeApi


def run(session, tool, **arguments):
    return tools.execute_function(tool, arguments, session)


def booking_at(step, session=None, **flow_data):
    session = session or Session()
    run(session, "start_flow", name="booking")
    session.step = step
    session.flow_data.update(flow_data)
    return session


def calls_to(api, path):
    return [call for call in api.calls if call["path"] == path]


def user_replies(session):
    """A new user message arrives (the agent loop counts these)."""
    session.user_turn += 1


# --- provider lookup ----------------------------------------------------------


def test_provider_search_lists_api_providers_and_completes_flow(api):
    session = Session()
    run(session, "start_flow", name="provider_lookup")

    result = run(session, "search_providers", specialty="primary_care", location="downtown")

    assert [p["name"] for p in result["providers"]] == ["Dr. Elena Brooks", "Dr. Marcus King"]
    assert calls_to(api, "/providers")[0]["params"] == {"specialty": "primary_care", "location": "downtown"}
    assert session.flow is None


def test_provider_search_with_no_results_stays_in_flow(api):
    api.routes[("GET", "/providers")] = {"success": True, "providers": []}
    session = Session()
    run(session, "start_flow", name="provider_lookup")

    result = run(session, "search_providers", location="lakeside")

    assert result["outcome"] == "none" and session.flow == "provider_lookup"


# --- identity -----------------------------------------------------------------


def test_one_match_verifies_and_shows_only_first_name(api):
    session = booking_at("identify_patient")

    result = run(session, "search_patient", phone="(555) 0101", date_of_birth="1985-04-12")

    assert result == {"success": True, "outcome": "one_match", "first_name": "Maya"}
    assert (session.patient_id, session.step) == ("pat_1001", "choose_care")
    assert calls_to(api, "/patients/search")[0]["params"] == {"phone": "555-0101", "dob": "1985-04-12"}


def test_second_miss_hands_off_identity_unclear(api):
    api.routes[("GET", "/patients/search")] = {"success": True, "matches": []}
    session = booking_at("identify_patient")

    first = run(session, "search_patient", phone="555-9999", date_of_birth="1990-01-01")
    assert first["outcome"] == "no_match" and not session.ended

    run(session, "search_patient", phone="555-9999", date_of_birth="1990-01-01")
    assert session.ended
    handoff_body = calls_to(api, "/handoffs")[0]["body"]
    assert handoff_body["reason"] == "identity_unclear"
    assert "555" not in handoff_body["summary"] and "1990" not in handoff_body["summary"]


def test_multiple_matches_reveal_nothing_then_zip_picks_one(api):
    api.routes[("GET", "/patients/search")] = {"success": True, "matches": [AVERY_A, AVERY_B]}
    session = booking_at("identify_patient")

    result = run(session, "search_patient", phone="555-0130", date_of_birth="1978-09-22")
    assert result == {"success": True, "outcome": "multiple_matches", "match_count": 2}
    assert session.step == "disambiguate" and session.patient_id is None

    run(session, "confirm_zip", zip_code="70116")
    assert (session.patient_id, session.step) == ("pat_1004", "choose_care")


def test_wrong_zip_hands_off(api):
    session = booking_at("disambiguate", candidates=[AVERY_A, AVERY_B])

    run(session, "confirm_zip", zip_code="99999")

    assert session.ended and session.patient_id is None
    assert calls_to(api, "/handoffs")[0]["body"]["reason"] == "identity_unclear"


def test_verified_patient_is_reused_in_a_new_booking(api):
    session = booking_at("identify_patient", Session(patient_id="pat_1001", patient_first_name="Maya"))

    result = run(session, "use_verified_patient")

    assert result["first_name"] == "Maya" and session.step == "choose_care"
    assert not calls_to(api, "/patients/search")


# --- availability, selection, confirmation, booking ----------------------------


def verified_session(step="choose_care", **flow_data):
    return booking_at(step, Session(patient_id="pat_1001", patient_first_name="Maya"), **flow_data)


def test_availability_shows_only_api_slots_with_provider_names(api):
    session = verified_session()

    result = run(session, "find_availability", specialty="primary_care", location="downtown")

    assert [s["slot_id"] for s in result["slots"]] == ["slot_4001", "slot_conflict_001"]
    assert result["slots"][0]["provider"] == "Dr. Elena Brooks" and result["slots"][0]["time"] == "Mon Dec 21, 9:00 AM"
    assert calls_to(api, "/availability")[0]["params"]["patientId"] == "pat_1001"
    assert session.step == "choose_slot"


def test_no_availability_stays_on_step(api):
    api.routes[("GET", "/availability")] = {"success": True, "slots": []}
    session = verified_session()

    result = run(session, "find_availability", specialty="dermatology", location="lakeside")

    assert result["outcome"] == "none" and session.step == "choose_care"


def test_cannot_select_a_slot_that_was_not_offered(api):
    session = verified_session()
    run(session, "find_availability", specialty="primary_care")

    result = run(session, "select_slot", slot_id="slot_9999")

    assert result["success"] is False and session.step == "choose_slot"


def test_cannot_book_before_confirm_step(api):
    session = verified_session()
    run(session, "find_availability", specialty="primary_care")

    result = run(session, "book_appointment")

    assert result["error"] == "book_appointment is not available at this point in the conversation"
    assert not calls_to(api, "/appointments")


BOOKED = {"appointmentId": "appt_1", "patientId": "pat_1001", "providerId": "prov_2001", "specialty": "primary_care",
          "location": "downtown", "startTime": "2026-12-21T09:00:00-05:00", "status": "scheduled"}


def held_slot_session(api, appointment_response):
    api.routes[("POST", "/appointments")] = appointment_response
    session = verified_session()
    run(session, "find_availability", specialty="primary_care")
    run(session, "select_slot", slot_id="slot_4001")
    assert session.step == "confirm_booking"
    user_replies(session)
    return session


def test_cannot_book_in_the_same_turn_the_slot_was_held(api):
    """The confirm step waits for the user (await_user), so 'book the 9am one' can't hold and book in one reply."""
    session = verified_session()
    run(session, "find_availability", specialty="primary_care")
    run(session, "select_slot", slot_id="slot_4001")

    assert "book_appointment" not in {t["function"]["name"] for t in tools.tools_for(session)}
    result = run(session, "book_appointment")
    assert result["error"] == "book_appointment is not available at this point in the conversation"
    assert not calls_to(api, "/appointments")

    user_replies(session)
    assert "book_appointment" in {t["function"]["name"] for t in tools.tools_for(session)}


def test_agent_loop_cannot_hold_and_book_in_one_reply(api):
    """End to end through the loop: the model tries select_slot then book_appointment in one turn."""
    from agent import loop
    from conftest import FakeClient, response, tool_call

    session = verified_session()
    run(session, "find_availability", specialty="primary_care")
    client_ = FakeClient([
        response(tool_calls=[tool_call("select_slot", {"slot_id": "slot_4001"})]),
        response(tool_calls=[tool_call("book_appointment", {}, call_id="call_2")]),
        response("You picked 9:00 AM with Dr. Elena Brooks. Shall I book it?"),
    ])

    loop.get_agent_reply(client_, "m", [{"role": "system", "content": ""}], session)

    offered_after_hold = {t["function"]["name"] for t in client_.requests[1]["tools"]}
    assert "book_appointment" not in offered_after_hold
    assert not calls_to(api, "/appointments") and session.step == "confirm_booking"


def test_books_the_held_slot_and_keeps_the_id_internal(api):
    session = held_slot_session(api, {"success": True, "appointment": BOOKED})

    result = run(session, "book_appointment")

    assert calls_to(api, "/appointments")[0]["body"] == {"patientId": "pat_1001", "slotId": "slot_4001", "confirmed": True}
    assert result["outcome"] == "booked" and result["appointment"]["provider"] == "Dr. Elena Brooks"
    assert "appt_1" not in str(result)
    assert session.booked_appointment_ids == ["appt_1"]
    assert session.flow is None and session.patient_id == "pat_1001"


@pytest.mark.parametrize("appointment", [
    {**BOOKED, "appointmentId": None},
    {**BOOKED, "status": "pending"},
    {**BOOKED, "patientId": "pat_9999"},
    {**BOOKED, "providerId": "prov_2002"},
    None,
])
def test_unconfirmable_booking_is_not_claimed_and_hands_off(api, appointment):
    session = held_slot_session(api, {"success": True, "appointment": appointment})

    result = run(session, "book_appointment")

    assert result["success"] is False and result.get("outcome") != "booked"
    assert session.booked_appointment_ids == []
    assert session.ended and calls_to(api, "/handoffs")[0]["body"]["reason"] == "api_failure"


def test_slot_taken_returns_to_remaining_slots(api):
    api.routes[("POST", "/appointments")] = {"success": False, "status": 409, "error_code": "slot_taken",
                                             "error": "That slot was just taken."}
    session = verified_session()
    run(session, "find_availability", specialty="primary_care")
    run(session, "select_slot", slot_id="slot_conflict_001")
    user_replies(session)

    result = run(session, "book_appointment")

    assert result["success"] is False and result["outcome"] == "slot_taken"
    assert [s["slot_id"] for s in result["remaining_slots"]] == ["slot_4001"]
    assert session.step == "choose_slot"


def test_choose_another_slot_goes_back_without_booking(api):
    session = verified_session()
    run(session, "find_availability", specialty="primary_care")
    run(session, "select_slot", slot_id="slot_4001")
    user_replies(session)

    run(session, "choose_another_slot")

    assert session.step == "choose_slot" and session.flow_data["selected"] is None
    assert not calls_to(api, "/appointments")


# --- outages --------------------------------------------------------------------


def test_503_hands_off_with_api_failure(api):
    api.routes[("GET", "/availability")] = {"success": False, "status": 503, "error_code": "downstream_unavailable",
                                            "error": "Scheduling system is temporarily unavailable."}
    session = verified_session()

    result = run(session, "find_availability", specialty="primary_care")

    assert result["error_code"] == "api_failure" and session.ended
    assert calls_to(api, "/handoffs")[0]["body"]["reason"] == "api_failure"
    assert "scheduling system is unavailable" in session.handoff_utterance


def test_unreachable_api_returns_error_without_claiming_handoff(api):
    down = {"success": False, "status": None, "error_code": "unreachable", "error": "Scheduling API unreachable"}
    api.routes[("GET", "/availability")] = down
    session = verified_session()

    result = run(session, "find_availability", specialty="primary_care")

    assert result == down and not session.ended


@pytest.mark.parametrize("typed, expected", [("5550101", "555-0101"), ("(555) 0101", "555-0101"),
                                              ("555-0101", "555-0101"), ("504-555-0101", "504-555-0101")])
def test_normalize_phone(typed, expected):
    assert normalize_phone(typed) == expected
