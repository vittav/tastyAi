# data-pipeline Specification

## Purpose

TBD - created by archiving change add-data-pipeline. Update Purpose after archive.

## Requirements

### Requirement: Load the raw dataset
The pipeline SHALL download RecipeNLG (`Mahimas/recipenlg`) from Hugging Face, cache it under `data/raw/`, read only the columns it needs and keep only rows where `source` is "Gathered". It SHALL NOT load the full dataset into memory with all columns.
 
#### Scenario: Only Gathered recipes are kept
- **WHEN** the raw data has rows with source "Gathered" and "Recipes1M"
- **THEN** only the "Gathered" rows go on to cleaning
 
#### Scenario: Cached download
- **WHEN** the dataset is already in `data/raw/`
- **THEN** the pipeline uses the cached copy and doesn't download it again

### Requirement: Clean the recipes
The pipeline SHALL parse `ingredients`, `directions` and `NER` from their stringified list form into real lists, and SHALL drop recipes that are broken or too thin to be useful.
 
#### Scenario: Stringified lists are parsed
- **WHEN** `ingredients` is the string `["1 c. sugar", "2 eggs"]`
- **THEN** it becomes the list `["1 c. sugar", "2 eggs"]`
 
#### Scenario: Unparseable rows are dropped
- **WHEN** a list column can't be parsed
- **THEN** the recipe is dropped
 
#### Scenario: Thin recipes are dropped
- **WHEN** a recipe has fewer than 3 ingredients, fewer than 2 direction steps, or more than 30 ingredients
- **THEN** it is dropped
 
#### Scenario: Duplicate titles
- **WHEN** two recipes have the same title ignoring case and extra spaces
- **THEN** only the first one is kept
 
#### Scenario: Stable id
- **WHEN** a recipe survives cleaning
- **THEN** it gets an `id` based on its original row index, so the same recipe always has the same id

### Requirement: Estimate cooking time
The pipeline SHALL set `total_time_min` by adding up the time mentions found in the directions, and SHALL set `time_is_estimated` to true when it had to fall back to a default.
 
#### Scenario: Minutes and hours are added up
- **WHEN** the directions say "bake 1 hour" and later "let rest 15 minutes"
- **THEN** `total_time_min` is 75 and `time_is_estimated` is false
 
#### Scenario: Ranges use the upper bound
- **WHEN** the directions say "bake 25 to 30 minutes" or "simmer 1-2 hours"
- **THEN** 30 minutes and 120 minutes are used
 
#### Scenario: Fractions and abbreviations
- **WHEN** the directions say "1 1/2 hours", "1/2 hr" or "10 mins"
- **THEN** they count as 90, 30 and 10 minutes
 
#### Scenario: Overnight
- **WHEN** the directions mention "overnight"
- **THEN** 480 minutes are added for it
 
#### Scenario: No time mentioned
- **WHEN** the directions have no time mention
- **THEN** `total_time_min` is 30 and `time_is_estimated` is true
 
#### Scenario: Times written as words
- **WHEN** the directions say "an hour", "three hours" or "half an hour"
- **THEN** they count as 60, 180 and 30 minutes
 
#### Scenario: Repeated actions don't add up
- **WHEN** the directions say "stir every 5 minutes"
- **THEN** that mention isn't counted
 
#### Scenario: Overnight counts once
- **WHEN** "overnight" appears more than once
- **THEN** 480 minutes are added only once
 
#### Scenario: Unrealistic totals are capped
- **WHEN** the sum is over 1440 minutes
- **THEN** `total_time_min` is 1440

### Requirement: Classify carb level
The pipeline SHALL set `carb_level` to "low", "medium" or "high" by counting how many `NER` items are high-carb. An item counts when its last word, in singular form, is a starch, flour, sugar, sweet or mix (full list in `carbs.py`), or when it contains "condensed milk". Using the last word avoids things like "sugar snap peas" or "rice vinegar".

#### Scenario: No high-carb ingredients
- **WHEN** no `NER` item counts as high-carb
- **THEN** `carb_level` is "low"

#### Scenario: One high-carb ingredient
- **WHEN** exactly one `NER` item counts
- **THEN** `carb_level` is "medium"

#### Scenario: Two or more
- **WHEN** two or more `NER` items count
- **THEN** `carb_level` is "high"

#### Scenario: Main word decides
- **WHEN** `NER` has "brown sugar", "flour tortillas", "sugar snap peas" and "rice vinegar"
- **THEN** only "brown sugar" and "flour tortillas" count, so `carb_level` is "high"

#### Scenario: Cake mix desserts
- **WHEN** `NER` has "chocolate cake mix" and "sweetened condensed milk"
- **THEN** both count, so `carb_level` is "high"

### Requirement: Tag cuisine
The pipeline SHALL set `cuisine` to one of "italian", "mexican", "asian", "indian", "french", "mediterranean", "american" or "other", using keyword lists. Keywords in the title count 2 points and keywords in `NER` count 1 point. The cuisine with the most points wins if it has at least 2 points; otherwise it's "other".
 
#### Scenario: Clear Italian recipe
- **WHEN** the title is "Chicken Cacciatore" and `NER` has parmesan, basil and oregano
- **THEN** `cuisine` is "italian"
 
#### Scenario: Not enough signal
- **WHEN** a recipe has only one weak keyword in `NER` (like "garlic")
- **THEN** `cuisine` is "other"
 
#### Scenario: Tie
- **WHEN** two cuisines have the same top score
- **THEN** the one whose keyword appears in the title wins, and if still tied it's "other"

### Requirement: Tag diets
The pipeline SHALL set `diet_tags` as a list that can contain "vegetarian", "vegan" and "gluten_free", based on the items in `NER` and the ingredients text, since NER is often incomplete. Gelatin, lard and suet count as meat.
 
#### Scenario: Vegetarian
- **WHEN** neither `NER` nor the ingredients mention meat, poultry, fish or seafood
- **THEN** `diet_tags` contains "vegetarian"
 
#### Scenario: Vegan
- **WHEN** the recipe is vegetarian and neither `NER` nor the ingredients mention dairy, eggs or honey
- **THEN** `diet_tags` contains "vegan" too
 
#### Scenario: Gluten free
- **WHEN** neither `NER` nor the ingredients mention wheat flour, bread, pasta, breadcrumbs, crackers or beer
- **THEN** `diet_tags` contains "gluten_free"
 
#### Scenario: Meat dish
- **WHEN** `NER` has chicken
- **THEN** `diet_tags` doesn't contain "vegetarian" or "vegan"
 
#### Scenario: NER misses something
- **WHEN** `NER` has no dairy but the ingredients say "1/2 c. butter"
- **THEN** `diet_tags` doesn't contain "vegan"
 
#### Scenario: Flour only in the ingredients text
- **WHEN** the ingredients say "2 c. flour" (not rice, almond, coconut or corn flour)
- **THEN** `diet_tags` doesn't contain "gluten_free"

### Requirement: Sample and save
The pipeline SHALL take a sample of `--sample-size` recipes (default 30000) with a fixed seed: two thirds (rounded up) from recipes with a known cuisine and the rest from "other". If either group runs short, the other one fills the gap, and the report says so. It SHALL save the result to `data/recipes_clean.parquet` with the columns `id`, `title`, `ingredients`, `directions`, `ner`, `link`, `total_time_min`, `time_is_estimated`, `carb_level`, `cuisine`, `diet_tags`.
 
#### Scenario: Same result every run
- **WHEN** the pipeline runs twice on the same input with the same seed
- **THEN** both outputs have exactly the same ids
 
#### Scenario: Two thirds known cuisines
- **WHEN** both groups have enough recipes
- **THEN** exactly ⌈2n/3⌉ recipes have a known cuisine and the rest are "other"
 
#### Scenario: One group runs short
- **WHEN** there aren't enough known-cuisine recipes
- **THEN** the rest is filled with "other" and the report says how many were topped up
 
#### Scenario: Fewer recipes than the sample size
- **WHEN** fewer recipes survive cleaning than the sample size
- **THEN** all of them are kept and the pipeline says so in its report
 
#### Scenario: Report
- **WHEN** the pipeline finishes
- **THEN** it prints row counts after each step and the counts per `carb_level`, `cuisine` and `time_is_estimated`
