import json
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch
from agent import ask_agent, MAX_TOOL_ROUNDS


class ChatTests(unittest.TestCase):
    @patch("agent.execute_tool")
    def test_offline_schedule(self, execute):
        execute.side_effect = [{"message":"first"}, {"message":"updated"}]
        q = "Show me the timetable for SY A on Monday."
        first = ask_agent(None, q)
        self.assertIn("updated", ask_agent(None, "What about Tuesday?", [dict(question=q,answer=first)]))
        execute.assert_called_with("get_division_schedule", dict(division="SY A",day="TUE"))
        with self.assertRaises(ValueError):
            ask_agent(None, "What about Tuesday?", [])

    @patch("agent.execute_tool", return_value={"message":"Busy"})
    def test_room(self, execute):
        history = [dict(question="Is room H309 free on Tuesday during periods 4 to 5?",answer="Busy")]
        ask_agent(None, "And period 7?", history)
        execute.assert_called_once_with("check_room_availability", dict(room_query="H309",day="TUE",start_period=7,end_period=7))

    @patch("agent.execute_tool", return_value={"rooms":[{"code":"H201"}]})
    def test_lab(self, execute):
        self.assertIn("H201", ask_agent(None, "Find available labs on Wednesday during period 7."))
        self.assertEqual(execute.call_args.args[1]["room_kind"], "LAB")

    def test_bounded_context(self):
        client = Mock()
        client.interactions.create.return_value = SimpleNamespace(steps=[],output_text="ok")
        history = [dict(question=str(i),answer="a"*2000) for i in range(8)]
        ask_agent(client, "Who teaches that?", history)
        sent = json.loads(client.interactions.create.call_args.kwargs["input"])
        self.assertEqual([h["question"] for h in sent["prior_turns"]], list("4567"))
        self.assertEqual(len(sent["prior_turns"][0]["answer"]),500)

    @patch("agent.execute_tool",return_value={"entries":[],"summary":["duplicate"]})
    def test_round_limit(self, execute):
        client = Mock()
        call = SimpleNamespace(type="function_call", name="get_division_schedule", arguments={},id="1")
        client.interactions.create.return_value = SimpleNamespace(steps=[call],id="abc")
        self.assertIn("maximum",ask_agent(client,"complex request"))
        self.assertEqual(client.interactions.create.call_count,MAX_TOOL_ROUNDS+1)
        self.assertNotIn("duplicate",str(client.interactions.create.call_args.kwargs["input"]))


if __name__ == "__main__":
    unittest.main()
