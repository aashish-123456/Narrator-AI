"""Metrics from ground truth vs system predictions."""
from __future__ import annotations


def _prf(tp: int, fp: int, fn: int) -> dict:
    prec = tp / (tp + fp) if (tp + fp) else 0.0
    rec = tp / (tp + fn) if (tp + fn) else 0.0
    f1 = 2 * prec * rec / (prec + rec) if (prec + rec) else 0.0
    return {
        "true_positives": tp,
        "false_positives": fp,
        "false_negatives": fn,
        "precision": round(prec, 4),
        "recall": round(rec, 4),
        "f1": round(f1, 4),
    }


def page_detection_metrics(ground_truth: list[dict], predicted_pages: set[int]) -> dict:
    labelled = {int(r["physical_page"]) for r in ground_truth}
    gt_table = {int(r["physical_page"]) for r in ground_truth if int(r["has_table"])}
    gt_not = {int(r["physical_page"]) for r in ground_truth if not int(r["has_table"])}
    pred = {p for p in predicted_pages if p in labelled}
    tp = len(gt_table & pred)
    fp = len([p for p in pred if p in gt_not])
    fn = len(gt_table - pred)
    return _prf(tp, fp, fn)


def results_tlf_metrics(ground_truth: list[dict], predicted_results_pages: set[int]) -> dict:
    labelled = {int(r["physical_page"]) for r in ground_truth}
    gt_pos = {int(r["physical_page"]) for r in ground_truth if int(r["results_tlf"])}
    gt_neg = {int(r["physical_page"]) for r in ground_truth if int(r["has_table"]) and not int(r["results_tlf"])}
    pred = {p for p in predicted_results_pages if p in labelled}
    tp = len(gt_pos & pred)
    fp = len([p for p in pred if p in gt_neg])
    fn = len(gt_pos - pred)
    return _prf(tp, fp, fn)
