import csv
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
KB_PATH = ROOT / "knowledge_base" / "guidelines.json"
NUTRITION_PATH = ROOT / "data" / "ingredients_nutrition_allergen_review.csv"


def retrieve_guidelines(allergies=None, diabetes=False, hypertension=False,
                        ingredients=None):
    data = json.loads(KB_PATH.read_text(encoding="utf-8"))
    allergy_set = {str(a).strip().casefold() for a in (allergies or [])}
    result = []
    for item in data["guidelines"]:
        category = item["category"]
        if (category == "allergy" and
                item["keyword"].strip().casefold() in allergy_set):
            result.append(item)
        elif category == "diabetes" and diabetes:
            result.append(item)
        elif category == "hypertension" and hypertension:
            result.append(item)

    if not ingredients or not (allergy_set or diabetes or hypertension):
        return result

    with NUTRITION_PATH.open(encoding="utf-8-sig", newline="") as f:
        rows = {r["ingredient"].strip().casefold(): r for r in csv.DictReader(f)}

    facts = []
    for name in ingredients:
        row = rows.get(str(name).strip().casefold())
        if row is None:
            facts.append(f"{name}: reference data unavailable; do not assume safety or zero nutrients.")
            continue
        fields = []
        if diabetes:
            fields.append("carbohydrates g/100 g: " + (row.get("carbohydrates_g_per_100g") or "unknown"))
        if hypertension:
            fields.append("sodium mg/100 g: " + (row.get("sodium_mg_per_100g") or "unknown"))
        for allergy in sorted(allergy_set):
            status = (row.get(f"{allergy}_allergy_status") or "unknown").strip().casefold()
            if status == "contains":
                fields.append(f"{allergy}: contains allergen; exclude")
            elif any(m in status for m in ("check_label", "possible", "usually", "varies")):
                fields.append(f"{allergy}: {status}; avoid unless actual product label confirms suitability")
            else:
                fields.append(f"{allergy}: {status}; absence of a recorded allergen is not proof of safety")
        notes = (row.get("notes") or "").strip()
        if notes:
            fields.append("reference notes: " + notes)
        facts.append(f"{name}: " + "; ".join(fields))

    guidance = ["Use the retrieved ingredient reference values as approximate planning data, not verified product-specific facts. Weigh ingredients on the reference basis (dry/raw where indicated). Do not invent missing values."]
    if allergy_set:
        guidance.append("Exclude confirmed allergens and ingredients explicitly flagged as requiring label verification when no actual label is available. Choose suitable alternatives only from the available list. Never claim an ingredient is allergen-free without evidence. If no suitable recipe is feasible, return an empty ingredients array and explain why.")
    if diabetes or hypertension:
        guidance.append("For each active nutrient, estimate each ingredient contribution as quantity_g / 100 times its per-100-g value. Sum contributions across all ingredients and choose realistic single-serving quantities within the user's existing limits. Do not treat missing values as zero. Match the reference food form and do not report estimates as independently validated.")
    result.append({
        "id": "ingredient_aware_context",
        "category": "ingredient_reference",
        "guideline": "\n".join(guidance + facts),
        "source": "Project ingredient reference CSV (approximate USDA-derived values and allergen review; not product certification)",
        "url": "data/ingredients_nutrition_allergen_review.csv"
    })
    return result
