## ADDED Requirements

### Requirement: Not a meal
Code SHALL drop results whose title says they're a seasoning, rub, spice mix, sauce, dressing or drink, before the model sees them, unless the request asks for one.

#### Scenario: Herb mix
- **WHEN** a dinner search returns "Italian Herb Mix With Parmesan"
- **THEN** it isn't a candidate

#### Scenario: Asked for a sauce
- **WHEN** the request is "a sauce for pasta"
- **THEN** sauces are kept
