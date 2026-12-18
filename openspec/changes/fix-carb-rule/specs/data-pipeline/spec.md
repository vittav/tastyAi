## MODIFIED Requirements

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
