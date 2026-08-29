"""
Evaluation - Test latency, accuracy, tool success
"""
from agent import run_agent

TEST_CASES = [
    ("What are your timings?", "answer_faq"),
    ("Price for haircut?", "answer_faq"),
    ("Book a haircut tomorrow at 2pm, my name is Priya", "book_appointment"),
    ("Hi", None),
    ("Where are you located?", "answer_faq"),
    ("Book facial tomorrow 10am for Rahul", "book_appointment"),
    ("Do you have home service?", "answer_faq"),
    ("I want to book spa on 2026-08-30 at 3pm, name is Ananya", "book_appointment"),
]

def run_eval():
    print("=== VoiceOps Evaluation ===\n")
    passed = 0
    total_latency = 0
    for msg, expected_tool in TEST_CASES:
        result = run_agent(msg)
        tools_used = [t["tool"] for t in result["tool_results"]]
        ok = expected_tool in tools_used if expected_tool else True
        status = "✅" if ok else "❌"
        if ok: passed += 1
        total_latency += result["latency"]
        print(f"{status} Caller: '{msg}'")
        print(f"   Ava: {result['reply'][:100]}")
        print(f"   Tools: {tools_used} | Latency: {result['latency']}s | Mode: {result['mode']}\n")
    
    print(f"=== Results: {passed}/{len(TEST_CASES)} passed | Avg latency: {total_latency/len(TEST_CASES):.2f}s ===")
    if passed == len(TEST_CASES):
        print("🎉 All tests passed! Ready for demo.")
    else:
        print("⚠️ Some tests failed - check agent logic.")

if __name__ == "__main__":
    run_eval()
