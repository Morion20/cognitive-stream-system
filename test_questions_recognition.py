#!/usr/bin/env python3
"""
Test script to verify that questions are correctly recognized
and the system continues iterating instead of stopping after first thought
"""

import sys
sys.path.insert(0, 'c:\\Agent_v0.2')

from backend.cycle.parser import parse_thinker_output, parse_context_manager_output

def test_english_question_recognition():
    """Test that English questions are recognized"""
    print("\n" + "="*70)
    print("TEST 1: English Question Recognition")
    print("="*70)
    
    # Simulate Thinker output with English tags and question
    thinker_output = """
[THOUGHT_1] I analyzed the initial task and identified three main components to solve. [/THOUGHT]
[QUESTION] What is the priority of each component - should I focus on performance first or functionality? [/QUESTION]
"""
    
    parsed = parse_thinker_output(thinker_output)
    
    print("Thinker output:")
    print(thinker_output)
    print("\nParsed result:")
    print(f"  Thought number: {parsed.get('thought_number')}")
    print(f"  Thought: {parsed.get('thought')}")
    print(f"  Question found: {bool(parsed.get('question'))}")
    print(f"  Question text: {parsed.get('question')}")
    
    # Verify question was detected
    has_question = bool(parsed.get('question'))
    if has_question:
        print("\n[PASS] Question was correctly recognized!")
        print("[PASS] System will CONTINUE to next iteration")
        return True
    else:
        print("\n[FAIL] Question was NOT recognized!")
        print("[FAIL] System would STOP after this thought")
        return False

def test_ukrainian_question_recognition():
    """Test that Ukrainian questions are still recognized"""
    print("\n" + "="*70)
    print("TEST 2: Ukrainian Question Recognition (backward compatibility)")
    print("="*70)
    
    # Simulate Thinker output with Ukrainian tags and question
    thinker_output = """
[ДУМКА_1] Я проаналізував початкову задачу і виявив три основні компоненти. [/ДУМКА]
[ПИТАННЯ] Який приоритет кожного компонента - спочатку продуктивність чи функціональність? [/ПИТАННЯ]
"""
    
    parsed = parse_thinker_output(thinker_output)
    
    print("Thinker output:")
    print(thinker_output)
    print("\nParsed result:")
    print(f"  Thought number: {parsed.get('thought_number')}")
    print(f"  Thought: {parsed.get('thought')}")
    print(f"  Question found: {bool(parsed.get('question'))}")
    print(f"  Question text: {parsed.get('question')}")
    
    # Verify question was detected
    has_question = bool(parsed.get('question'))
    if has_question:
        print("\n[PASS] Question was correctly recognized!")
        print("[PASS] System will CONTINUE to next iteration")
        return True
    else:
        print("\n[FAIL] Question was NOT recognized!")
        print("[FAIL] System would STOP after this thought")
        return False

def test_no_question_stop():
    """Test that system stops when there's no question"""
    print("\n" + "="*70)
    print("TEST 3: No Question = Stop (final answer)")
    print("="*70)
    
    # Simulate Thinker output WITHOUT question (final conclusion)
    thinker_output = """
[THOUGHT_5] Based on all the analysis, the optimal solution is to implement caching with Redis. [/THOUGHT]
"""
    
    parsed = parse_thinker_output(thinker_output)
    
    print("Thinker output:")
    print(thinker_output)
    print("\nParsed result:")
    print(f"  Thought number: {parsed.get('thought_number')}")
    print(f"  Thought: {parsed.get('thought')}")
    print(f"  Question found: {bool(parsed.get('question'))}")
    print(f"  Question text: {parsed.get('question')}")
    
    # Verify no question was detected
    has_question = bool(parsed.get('question'))
    if not has_question:
        print("\n[PASS] No question detected - this is correct!")
        print("[PASS] System will STOP (task completed)")
        return True
    else:
        print("\n[FAIL] Question should not be present!")
        print("[FAIL] This should be a final answer")
        return False

def test_context_manager_parsing():
    """Test that Context Manager output is parsed correctly"""
    print("\n" + "="*70)
    print("TEST 4: Context Manager Output Parsing (English)")
    print("="*70)
    
    # Simulate Context Manager output with English tags
    context_output = """
[DATA_FOR_THINKER]
FOCUS: Performance bottleneck analysis
FACTS:
1. Database queries take 80% of total time
2. Current average query: 2.5 seconds
3. Cache hit rate: 15%
PROGRESS: Identified DB as primary bottleneck
NEXT: Analyze slow queries and missing indexes
[/DATA_FOR_THINKER]

[COMMAND_FOR_SYSTEM]
MODE: critical
PRIORITY: Fix database query performance
[/COMMAND_FOR_SYSTEM]
"""
    
    parsed = parse_context_manager_output(context_output)
    
    print("Context Manager output:")
    print(context_output)
    print("\nParsed result:")
    print(f"  Data found: {bool(parsed.get('data_for_thinker'))}")
    print(f"  Command found: {bool(parsed.get('system_command'))}")
    
    # Verify both parts were detected
    has_data = bool(parsed.get('data_for_thinker'))
    has_command = bool(parsed.get('system_command'))
    
    if has_data and has_command:
        print("\n[PASS] Context Manager output correctly parsed!")
        print("[PASS] System will continue with Thinker using this data")
        return True
    else:
        print(f"\n[FAIL] Parsing failed!")
        print(f"  Data parsed: {has_data}")
        print(f"  Command parsed: {has_command}")
        return False

def main():
    print("\n" + "="*70)
    print("QUESTIONS RECOGNITION TEST SUITE")
    print("="*70)
    print("This tests that the system correctly recognizes questions")
    print("and continues iterating instead of stopping after first thought")
    
    results = []
    
    # Run all tests
    results.append(("English question recognition", test_english_question_recognition()))
    results.append(("Ukrainian question recognition", test_ukrainian_question_recognition()))
    results.append(("No question = stop condition", test_no_question_stop()))
    results.append(("Context Manager parsing", test_context_manager_parsing()))
    
    # Summary
    print("\n" + "="*70)
    print("SUMMARY")
    print("="*70)
    
    passed = 0
    for test_name, result in results:
        status = "PASS" if result else "FAIL"
        print(f"[{status}] {test_name}")
        if result:
            passed += 1
    
    total = len(results)
    print(f"\nTotal: {passed}/{total} tests passed")
    
    if passed == total:
        print("\n✓ ALL TESTS PASSED - System will correctly handle questions!")
        print("✓ System will now continue iterating when questions are present")
        return 0
    else:
        print(f"\n✗ {total - passed} test(s) failed")
        return 1

if __name__ == "__main__":
    sys.exit(main())
