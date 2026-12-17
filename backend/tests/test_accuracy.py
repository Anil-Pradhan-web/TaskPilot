"""
TaskPilot AI — Accuracy Measurement & Threshold Verification Suite

Measures deterministic extraction, deduplication, and validation accuracy
against backend/tests/golden_dataset.json with real pytest threshold assertions.
Run CLI summary: python -m tests.test_accuracy
Run pytest:      pytest tests/test_accuracy.py -v
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from agents.agent_2_extraction_agent import ExtractionAgent
from agents.agent_2_validation import TaskValidator
from agents.agent_3_fusion_agent import FusionAgent


def load_dataset():
    dataset_path = os.path.join(os.path.dirname(__file__), "golden_dataset.json")
    with open(dataset_path, "r", encoding="utf-8") as f:
        return json.load(f)


def _measure_extraction(verbose: bool = True) -> dict:
    if verbose:
        print("=" * 60)
        print("TEST 1: Hidden Task Extraction Accuracy")
        print("=" * 60)

    agent = ExtractionAgent()
    validator = TaskValidator()
    dataset = load_dataset()

    extraction_cases = [d for d in dataset if d.get("type") != "deduplication"]
    total_expected = 0
    total_found = 0
    total_false_positives = 0
    correct_urgency = 0

    for case in extraction_cases:
        source = case["source"]
        input_data = case["input"]
        expected = case.get("expected_tasks", [])
        min_expected = case.get("expected_hidden_count_min", 0)

        validator.reset()
        raw_tasks = agent.extract_hidden_tasks(source, input_data)
        validated_tasks = validator.validate_batch(raw_tasks, source)

        matched = 0
        for exp in expected:
            title_contains = exp.get("title_contains", "").lower()
            for task in validated_tasks:
                if title_contains in task.get("title", "").lower():
                    matched += 1
                    if task.get("urgency") == exp.get("urgency"):
                        correct_urgency += 1
                    break

        total_expected += max(len(expected), min_expected)
        total_found += matched
        total_false_positives += max(0, len(validated_tasks) - len(expected))

        if verbose:
            status = "PASS" if matched >= min_expected else "FAIL"
            print(f"  [{status}] {case['id']}: {case['description']}")
            print(f"          Expected: {len(expected)} tasks, Found: {len(validated_tasks)} tasks, Matched: {matched}")

    recall = total_found / total_expected if total_expected > 0 else 0.0
    precision = total_found / (total_found + total_false_positives) if (total_found + total_false_positives) > 0 else 0.0
    f1 = 2 * precision * recall / (precision + recall) if (precision + recall) > 0 else 0.0
    urgency_acc = correct_urgency / total_expected if total_expected > 0 else 0.0

    if verbose:
        print(f"\n  --- Results ---")
        print(f"  Recall:    {recall:.1%} ({total_found}/{total_expected})")
        print(f"  Precision: {precision:.1%}")
        print(f"  F1 Score:  {f1:.1%}")
        print(f"  Urgency Accuracy: {correct_urgency}/{total_expected} ({urgency_acc:.1%})\n")

    return {"recall": recall, "precision": precision, "f1": f1, "urgency_accuracy": urgency_acc}


def _measure_deduplication(verbose: bool = True) -> dict:
    if verbose:
        print("=" * 60)
        print("TEST 2: Deduplication Accuracy")
        print("=" * 60)

    agent = FusionAgent()
    dataset = load_dataset()
    dedup_cases = [d for d in dataset if d.get("type") == "deduplication"]

    correct = 0
    total = len(dedup_cases)
    total_confidence = 0.0

    for case in dedup_cases:
        result = agent.check_duplicate(case["task_a"], case["task_b"])
        predicted_dup = result.get("is_duplicate", False)
        confidence = result.get("confidence", 0.0)
        match = predicted_dup == case["expected_is_duplicate"]
        if match:
            correct += 1
        total_confidence += confidence

        if verbose:
            status = "PASS" if match else "FAIL"
            print(f"  [{status}] {case['id']}: {case['description']}")
            print(
                f"          Expected: {'duplicate' if case['expected_is_duplicate'] else 'unique'}, "
                f"Got: {'duplicate' if predicted_dup else 'unique'} (confidence: {confidence:.3f})"
            )

    accuracy = correct / total if total > 0 else 0.0
    avg_confidence = total_confidence / total if total > 0 else 0.0

    if verbose:
        print(f"\n  --- Results ---")
        print(f"  Accuracy:    {accuracy:.1%} ({correct}/{total})")
        print(f"  Avg Confidence: {avg_confidence:.3f}\n")

    return {"accuracy": accuracy, "avg_confidence": avg_confidence}


def _measure_validation(verbose: bool = True) -> dict:
    if verbose:
        print("=" * 60)
        print("TEST 3: Validation Layer (Noise Filtering)")
        print("=" * 60)

    validator = TaskValidator()
    noise_tasks = [
        {"title": "test", "urgency": "medium"},
        {"title": "update", "urgency": "high"},
        {"title": "fix this", "urgency": "critical"},
        {"title": "follow up", "urgency": "medium"},
        {"title": "AB", "urgency": "low"},
        {"title": "", "urgency": "medium"},
        {"title": "Fix production database connection pool timeout", "urgency": "high", "confidence": 0.85},
        {"title": "Review and approve OAuth PR #212", "urgency": "medium", "confidence": 0.9, "assignee": "user-002"},
        {"title": "Deploy hotfix to production environment by EOD", "urgency": "critical", "confidence": 0.95, "deadline": "today"},
    ]

    passed = 0
    filtered = 0
    for task in noise_tasks:
        result = validator.validate(task.copy(), "email")
        if result is not None:
            passed += 1
            if verbose:
                print(f"  [PASS] '{task['title'][:50]}' -> kept")
        else:
            filtered += 1
            if verbose:
                print(f"  [FILTERED] '{task['title'][:50]}' -> removed")

    if verbose:
        print(f"\n  --- Results ---")
        print(f"  Valid tasks kept:    {passed}/3")
        print(f"  Noise filtered:      {filtered}/{len(noise_tasks) - 3}\n")

    return {"passed": passed, "filtered": filtered}


def test_extraction_accuracy():
    metrics = _measure_extraction(verbose=False)
    assert metrics["recall"] >= 0.85
    assert metrics["precision"] >= 0.85
    assert metrics["urgency_accuracy"] >= 0.85


def test_deduplication_accuracy():
    metrics = _measure_deduplication(verbose=False)
    assert metrics["accuracy"] >= 0.85


def test_validation_accuracy():
    metrics = _measure_validation(verbose=False)
    assert metrics["passed"] == 3
    assert metrics["filtered"] == 6


def run_all_tests():
    print("\n" + "=" * 60)
    print("TaskPilot AI — Accuracy Measurement Suite")
    print("=" * 60 + "\n")

    ext = _measure_extraction(verbose=True)
    dedup = _measure_deduplication(verbose=True)
    val = _measure_validation(verbose=True)

    print("=" * 60)
    print("OVERALL SUMMARY")
    print("=" * 60)
    print(f"  Extraction Recall:      {ext['recall']:.1%}")
    print(f"  Extraction F1:          {ext['f1']:.1%}")
    print(f"  Deduplication Accuracy: {dedup['accuracy']:.1%}")
    print(f"  Validation Noise Filter:{val['filtered']} tasks removed")
    print("=" * 60)


if __name__ == "__main__":
    run_all_tests()
