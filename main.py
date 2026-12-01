
import csv
import json
import re
from pathlib import Path


# ==========================================
# 1. File paths
# ==========================================

BASE_DIR = Path(__file__).resolve().parent

JSON_FILE = BASE_DIR / "recipes_for_validation.json"
CSV_FILE = BASE_DIR / "ingredients_nutrition_allergen_review.csv"

RESULTS_FILE = BASE_DIR / "nutrition_validation_results.csv"
COMPARISON_FILE = BASE_DIR / "prompt_rag_comparison.csv"


# ==========================================
# 2. Helper functions
# ==========================================

def normalize_name(name):
    """Normalize ingredient names for matching."""
    name = str(name).strip().lower()
    name = re.sub(r"[^a-z0-9 ]", "", name)
    name = re.sub(r"\s+", " ", name)
    return name


def parse_number(value):
    """
    Extract a number from a CSV or JSON value.
    Examples: 12.5, ~28, ~800
    """
    if value is None:
        return None

    value = str(value).strip().replace(",", "")

    if not value:
        return None

    match = re.search(r"-?\d+(?:\.\d+)?", value)

    if not match:
        return None

    return float(match.group())


def format_number(value):
    if value is None:
        return "N/A"

    return round(value, 2)


def classify(total, limit):
    # Do not classify if no limit is specified.
    if limit is None:
        return None

    if total is None:
        return "INCOMPLETE"

    if total <= limit:
        return "LOW"

    return "HIGH"


# ==========================================
# 3. Load nutrition CSV
# ==========================================

def load_nutrition_data():
    nutrition_data = {}

    if not CSV_FILE.exists():
        raise FileNotFoundError(
            f"Nutrition CSV file not found: {CSV_FILE}"
        )

    with open(CSV_FILE, "r", encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file)

        required_columns = [
            "ingredient",
            "carbohydrates_g_per_100g",
            "sugar_g_per_100g",
            "sodium_mg_per_100g",
            "egg_allergy_status",
            "banana_allergy_status"
        ]

        missing_columns = [
            column for column in required_columns
            if column not in (reader.fieldnames or [])
        ]

        if missing_columns:
            raise ValueError(
                "Missing CSV columns: " + ", ".join(missing_columns)
            )

        for row in reader:
            ingredient_name = normalize_name(
                row.get("ingredient", "")
            )

            if not ingredient_name:
                continue

            nutrition_data[ingredient_name] = {
                "carbs": parse_number(
                    row.get("carbohydrates_g_per_100g")
                ),
                "sugar": parse_number(
                    row.get("sugar_g_per_100g")
                ),
                "sodium": parse_number(
                    row.get("sodium_mg_per_100g")
                ),
                "egg_status": normalize_name(
                    row.get("egg_allergy_status", "")
                ),
                "banana_status": normalize_name(
                    row.get("banana_allergy_status", "")
                ),
                "notes": row.get("notes", "")
            }

    print(
        f"Loaded {len(nutrition_data)} ingredients from nutrition CSV."
    )

    return nutrition_data


# ==========================================
# 4. Allergy validation
# ==========================================

def check_allergies(recipe, nutrition_data):
    allergies = recipe.get("allergies", [])

    if isinstance(allergies, str):
        allergies = [allergies]

    allergies = [
        normalize_name(item) for item in allergies
    ]

    supported_allergies = ["egg", "banana"]

    requested = [
        allergy for allergy in supported_allergies
        if allergy in allergies
    ]

    if not requested:
        return "No allergies specified for this test case."

    ingredients = recipe.get("ingredients", [])
    messages = []

    for allergy in requested:

        matches = []
        warnings = []

        for item in ingredients:
            ingredient_name = normalize_name(
                item.get("name", "")
            )

            data = nutrition_data.get(ingredient_name, {})

            if allergy == "egg":
                status = data.get("egg_status", "")
            else:
                status = data.get("banana_status", "")

            # Direct egg or banana ingredient
            if ingredient_name == allergy:
                matches.append(ingredient_name)

            elif status == "contains":
                matches.append(ingredient_name)

            # Ingredients that may contain egg
            elif allergy == "egg" and (
                "possible" in status
                or "usually" in status
                or "varies" in status
            ):
                warnings.append(ingredient_name)

        if matches:
            messages.append(
                f"WARNING: {allergy} allergy detected in: "
                + ", ".join(sorted(set(matches)))
            )

        elif warnings:
            messages.append(
                f"CAUTION: Check product labels for possible {allergy}: "
                + ", ".join(sorted(set(warnings)))
            )

        else:
            messages.append(
                f"No matching {allergy} ingredient found in this recipe."
            )

    return " | ".join(messages)


# ==========================================
# 5. Calculate one recipe
# ==========================================

def calculate_recipe(recipe, nutrition_data):

    total_carbs = 0
    total_sugar = 0
    total_sodium = 0

    complete = True
    ingredient_details = []

    ingredients = recipe.get("ingredients", [])

    for item in ingredients:

        name = item.get("name", "Unknown")
        ingredient_name = normalize_name(name)

        quantity = parse_number(item.get("quantity_g"))

        data = nutrition_data.get(ingredient_name)

        if data is None or quantity is None:
            complete = False

            ingredient_details.append(
                f"{name}: Nutrition data unavailable "
                f"or quantity missing"
            )

            continue

        carbs_per_100g = data["carbs"]
        sugar_per_100g = data["sugar"]
        sodium_per_100g = data["sodium"]

        if (
            carbs_per_100g is None
            or sugar_per_100g is None
            or sodium_per_100g is None
        ):
            complete = False

            ingredient_details.append(
                f"{name} ({quantity} g): Incomplete nutrition data"
            )

            continue

        # Calculate nutrition based on actual ingredient weight
        carbs = carbs_per_100g * quantity / 100
        sugar = sugar_per_100g * quantity / 100
        sodium = sodium_per_100g * quantity / 100

        total_carbs += carbs
        total_sugar += sugar
        total_sodium += sodium

        ingredient_details.append(
            f"{name} ({quantity} g): "
            f"Carbs={format_number(carbs)} g, "
            f"Sugar={format_number(sugar)} g, "
            f"Sodium={format_number(sodium)} mg"
        )

    if complete:
        nutrition_status = "COMPLETE"
    else:
        nutrition_status = "INCOMPLETE"

    # Do not treat missing data as zero.
    if not complete:
        carbs_result = None
        sugar_result = None
        sodium_result = None
    else:
        carbs_result = total_carbs
        sugar_result = total_sugar
        sodium_result = total_sodium

    # Read limits directly from JSON
    carb_limit = parse_number(recipe.get("carb_limit"))
    sugar_limit = parse_number(recipe.get("sugar_limit"))
    sodium_limit = parse_number(recipe.get("sodium_limit"))

    return {
        "test_case_id": recipe.get("test_case_id", ""),
        "method": recipe.get("method", ""),
        "recipe_name": recipe.get("recipe_name", ""),

        "diabetes": recipe.get("diabetes", False),
        "hypertension": recipe.get("hypertension", False),

        "ingredients": " || ".join(ingredient_details),

        "total_carbs": format_number(carbs_result),
        "carb_limit": format_number(carb_limit),
        "carbs_status": classify(carbs_result, carb_limit),

        "total_sugar": format_number(sugar_result),
        "sugar_limit": format_number(sugar_limit),
        "sugar_status": classify(sugar_result, sugar_limit),

        "total_sodium": format_number(sodium_result),
        "sodium_limit": format_number(sodium_limit),
        "sodium_status": classify(sodium_result, sodium_limit),

        "nutrition_status": nutrition_status,

        "allergy_result": check_allergies(
            recipe, nutrition_data
        )
    }


# ==========================================
# 6. Save validation results
# ==========================================

def save_validation_results(results):

    if not results:
        print("No recipe results to save.")
        return

    fieldnames = list(results[0].keys())

    with open(
        RESULTS_FILE,
        "w",
        encoding="utf-8-sig",
        newline=""
    ) as file:

        writer = csv.DictWriter(
            file,
            fieldnames=fieldnames
        )

        writer.writeheader()
        writer.writerows(results)

    print(f"\nValidation results saved to: {RESULTS_FILE}")


# ==========================================
# 7. Compare Prompt Only and RAG Assisted
# ==========================================

def save_comparison(results):

    grouped = {}

    for result in results:

        test_id = result["test_case_id"]
        method = result["method"]

        if test_id not in grouped:
            grouped[test_id] = {}

        grouped[test_id][method] = result

    comparison_rows = []

    for test_id in sorted(grouped.keys()):

        prompt = grouped[test_id].get("prompt_only")
        rag = grouped[test_id].get("rag_assisted")

        if prompt is None or rag is None:
            continue

        row = {
            "test_case_id": test_id,

            "prompt_recipe": prompt["recipe_name"],
            "rag_recipe": rag["recipe_name"],

            "prompt_carbs": prompt["total_carbs"],
            "rag_carbs": rag["total_carbs"],

            "prompt_sugar": prompt["total_sugar"],
            "rag_sugar": rag["total_sugar"],

            "prompt_sodium": prompt["total_sodium"],
            "rag_sodium": rag["total_sodium"],

            "prompt_nutrition_status": prompt["nutrition_status"],
            "rag_nutrition_status": rag["nutrition_status"],

            "prompt_allergy_result": prompt["allergy_result"],
            "rag_allergy_result": rag["allergy_result"]
        }

        comparison_rows.append(row)

    if not comparison_rows:
        print("No matching Prompt Only and RAG Assisted pairs found.")
        return

    fieldnames = list(comparison_rows[0].keys())

    with open(
        COMPARISON_FILE,
        "w",
        encoding="utf-8-sig",
        newline=""
    ) as file:

        writer = csv.DictWriter(
            file,
            fieldnames=fieldnames
        )

        writer.writeheader()
        writer.writerows(comparison_rows)

    print(f"Comparison results saved to: {COMPARISON_FILE}")


# ==========================================
# 8. Main program
# ==========================================

def main():

    print("=" * 60)
    print("SMART AI NUTRITION SYSTEM")
    print("Nutrition and Allergy Validator")
    print("=" * 60)

    if not JSON_FILE.exists():
        raise FileNotFoundError(
            f"JSON file not found: {JSON_FILE}"
        )

    # Load nutrition database
    nutrition_data = load_nutrition_data()

    # Load recipe JSON
    with open(JSON_FILE, "r", encoding="utf-8") as file:
        recipes = json.load(file)

    if not isinstance(recipes, list):
        raise ValueError(
            "The JSON file must contain a list of recipe records."
        )

    print(f"Loaded {len(recipes)} recipe records.")

    results = []

    # Validate all recipes
    for recipe in recipes:

        result = calculate_recipe(
            recipe,
            nutrition_data
        )

        results.append(result)

        print("\n" + "-" * 60)
        print(
            f"{result['test_case_id']} - "
            f"{result['method'].upper()}"
        )
        print(f"Recipe: {result['recipe_name']}")

        print("\nIngredient nutrition:")
        print(result["ingredients"])

        print("\nTOTAL:")
        print(f"Carbohydrates: {result['total_carbs']} g")
        print(f"Sugar: {result['total_sugar']} g")
        print(f"Sodium: {result['total_sodium']} mg")

        print("\nNutrition Data Status:")
        print(result["nutrition_status"])

        print("\nClassification:")

        if result["carbs_status"] is not None:
            print(f"Carbohydrates: {result['carbs_status']}")

        if result["sugar_status"] is not None:
            print(f"Sugar: {result['sugar_status']}")

        if result["sodium_status"] is not None:
            print(f"Sodium: {result['sodium_status']}")

        print("\nAllergy Check:")
        print(result["allergy_result"])

    # Save output files
    save_validation_results(results)
    save_comparison(results)

    print("\n" + "=" * 60)
    print("VALIDATION COMPLETED")
    print(f"Recipes processed: {len(results)}")
    print("=" * 60)


if __name__ == "__main__":
    main()
