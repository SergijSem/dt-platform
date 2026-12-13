"""Статистичний аналіз експерименту Г-01."""

import csv
import math
import statistics

MIN_EFFECT = 0.20

T975 = [
    12.706, 4.303, 3.182, 2.776, 2.571, 2.447,
    2.365, 2.306, 2.262, 2.228, 2.201, 2.179,
    2.160, 2.145, 2.131, 2.120, 2.110, 2.101,
    2.093, 2.086, 2.080, 2.074, 2.069, 2.064,
    2.060, 2.056, 2.052, 2.048, 2.045, 2.042
]


def t975(nu):
    return T975[min(30, max(1, math.floor(nu))) - 1]


runs = {"A": [], "B": []}

with open("results/experiment.csv", newline="", encoding="utf-8") as f:
    for row in csv.DictReader(f):
        runs[row["variant"]].append(float(row["median_ms"]))

for name in ("A", "B"):
    if len(runs[name]) < 2:
        raise RuntimeError(f"Недостатньо прогонів для варіанта {name}")

lines = [
    "| Варіант | n | Середнє, мс | s, мс | Інтервал 95 %, мс |",
    "|---|---:|---:|---:|---:|"
]

stat = {}

for name, values in runs.items():
    n = len(values)
    mean = statistics.mean(values)
    sd = statistics.stdev(values)
    half = t975(n - 1) * sd / math.sqrt(n)

    stat[name] = (n, mean, sd)

    lines.append(
        f"| {name} | {n} | {mean:.1f} | {sd:.2f} | "
        f"{mean-half:.1f} ... {mean+half:.1f} |"
    )

(na, ma, sa) = stat["A"]
(nb, mb, sb) = stat["B"]

va = sa**2 / na
vb = sb**2 / nb

diff = ma - mb
t = diff / math.sqrt(va + vb)

nu = (va + vb)**2 / (
    va**2 / (na - 1) + vb**2 / (nb - 1)
)

critical = t975(nu)
half = critical * math.sqrt(va + vb)

pooled = math.sqrt(
    ((na - 1) * sa**2 + (nb - 1) * sb**2)
    / (na + nb - 2)
)

d = diff / pooled if pooled else float("inf")
low = (diff - half) / ma if ma else 0
rejected = abs(t) > critical
reduction = diff / ma if ma else 0

verdict = (
    "досягнуто"
    if rejected and low >= MIN_EFFECT
    else "не досягнуто"
)

lines += [
    "",
    f"- Різниця A − B: {diff:.1f} мс.",
    f"- Інтервал 95 % різниці: {diff-half:.1f} ... {diff+half:.1f} мс.",
    f"- Велч: t = {t:.2f}, ν = {nu:.1f}, критичне значення = {critical:.3f}.",
    f"- H0 {'відхилено' if rejected else 'не відхилено'}.",
    f"- Розмір ефекту Cohen's d = {d:.2f}.",
    f"- Відносне зменшення: {reduction:.1%}.",
    f"- Нижня межа зменшення: {low:.1%}.",
    f"- Практичний поріг 20 %: {verdict}."
]

report = "\n".join(lines)

print(report)

with open("results/experiment.md", "w", encoding="utf-8") as f:
    f.write("# Результати експерименту Г-01\n\n")
    f.write(report + "\n")
