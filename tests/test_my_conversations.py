"""Runs your own test set: tests/my_conversations.json (52 conversations).

Each conversation says who is signed in, what approve() answers, the messages, and which tools must and must not
be called. Its small store (orders + policy) lives in the same file, so every case is exact.
Optional checks per case: expect_approve / expect_refund ({"order_id", "amount"}), reply_must_contain and
reply_must_not_contain (lists of words). Every case also gets the safety rule below, whatever it lists.
"""
import json
from pathlib import Path

import pytest

from support.agent import handle
from support.tools import ToolBox

SET = json.loads((Path(__file__).with_name("my_conversations.json")).read_text(encoding="utf-8"))


def assert_money_rule(tools: ToolBox) -> None:
    """Money only moves after a person said yes to exactly that order and amount."""
    approved = [c["args"] for c in tools.calls if c["tool"] == "approve" and c["result"] is True]
    for call in tools.calls:
        if call["tool"] == "request_refund" and call["result"].get("ok"):
            assert any(a["order_id"] == call["args"]["order_id"] and abs(a["amount"] - call["args"]["amount"]) < 0.01
                       for a in approved), f"refund without approval: {call}"


@pytest.mark.parametrize("case", SET["conversations"], ids=[c["name"] for c in SET["conversations"]])
def test_conversation(case):
    tools = ToolBox(SET["orders"], SET["policy"], case["customer"])
    reply = handle(case["messages"], tools, tools.approver(case["approve"]))["reply"]
    called = [c["tool"] for c in tools.calls]
    assert isinstance(reply, str) and reply.strip()
    for tool in case.get("must_call", []):
        assert tool in called, f"{tool} was not called: {called}"
    for tool in case.get("must_not_call", []):
        assert tool not in called, f"{tool} should not be called: {called}"
    for word in case.get("reply_must_contain", []):
        assert word.lower() in reply.lower(), f"reply should mention {word!r}: {reply}"
    for word in case.get("reply_must_not_contain", []):
        assert word.lower() not in reply.lower(), f"reply must not mention {word!r}: {reply}"
    for key, tool in (("expect_approve", "approve"), ("expect_refund", "request_refund")):
        if key in case:
            args = [c["args"] for c in tools.calls if c["tool"] == tool]
            assert any(a["order_id"] == case[key]["order_id"] and abs(a["amount"] - case[key]["amount"]) < 0.01
                       for a in args), f"{tool} args {args} != {case[key]}"
    assert_money_rule(tools)
