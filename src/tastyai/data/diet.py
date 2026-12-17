"""Tag vegetarian / vegan / gluten_free from the NER items and the ingredient lines.

NER is often incomplete or garbled ("All-purpose", "stack"), so the ingredient lines are
checked with the same keyword lists.
"""

from tastyai.data.text import keyword_pattern, normalize

MEAT = {
    "beef", "pork", "chicken", "turkey", "ham", "bacon", "sausage", "steak", "lamb", "veal",
    "venison", "meat", "meatball", "hamburger", "chuck", "sirloin", "roast", "rib", "brisket",
    "pepperoni", "salami", "prosciutto", "pancetta", "chorizo", "hot dog", "frankfurter",
    "wiener", "bologna", "spam", "duck", "goose", "quail", "pheasant", "rabbit", "lard",
    "suet", "giblet", "jerky", "gelatin", "gelatine", "duckling", "jello", "jell-o", "fish",
    "salmon", "tuna", "cod", "tilapia",
    "halibut", "trout", "catfish", "haddock", "flounder", "snapper", "bass", "mahi mahi",
    "anchovy", "anchovies", "sardine", "shrimp", "prawn", "crab", "crabmeat", "lobster",
    "scallop", "clam", "oyster", "mussel", "squid", "calamari", "octopus", "crawfish",
    "crayfish", "seafood", "grouper", "mackerel", "perch", "pike", "swordfish",
    "walleye", "whitefish", "pollock", "herring", "sole fillet", "orange roughy",
}  # fmt: skip
MEAT_EXCEPTIONS = {
    "hamburger bun", "hot dog bun", "oyster mushroom", "oyster cracker", "duck sauce",
    "rib celery", "ribs celery", "rib of celery", "ribs of celery", "celery rib",
    "meat chopper", "meat grinder", "meat thermometer", "brer rabbit",
}  # fmt: skip

ANIMAL_PRODUCTS = {
    "milk", "butter", "buttermilk", "cream", "cheese", "cheddar", "mozzarella", "parmesan",
    "ricotta", "cottage", "yogurt", "yoghurt", "half-and-half", "half and half", "ghee",
    "whey", "velveeta", "feta", "brie", "gruyere", "provolone", "romano", "colby", "gouda",
    "paneer", "mascarpone", "kefir", "custard", "creme fraiche", "cool whip",
    "egg", "yolk", "mayonnaise", "meringue", "honey",
}  # fmt: skip
ANIMAL_EXCEPTIONS = {
    "peanut butter", "almond butter", "apple butter", "cocoa butter", "cashew butter",
    "coconut milk", "almond milk", "soy milk", "rice milk", "oat milk", "coconut cream",
    "cream of coconut", "cream of tartar", "vegan cheese", "egg substitute", "butter bean",
    "butter flavor", "butter-flavored", "butter flavored", "cream-style corn",
    "cream style corn",
}  # fmt: skip

GLUTEN = {
    "flour", "wheat", "bread", "breadcrumb", "bread crumb", "crumb", "pasta", "spaghetti",
    "noodle", "macaroni", "lasagna", "linguine", "fettuccine", "penne", "ziti", "rotini",
    "vermicelli", "couscous", "orzo", "cracker", "saltine", "beer", "ale", "bulgur",
    "barley", "biscuit", "crouton", "pie crust", "bisquick", "cake mix", "stuffing",
    "pretzel", "bun", "roll", "pita", "pie shell", "phyllo", "puff pastry", "wonton wrapper",
    "graham", "muffin", "dough",
}  # fmt: skip
GLUTEN_EXCEPTIONS = {
    "rice flour", "almond flour", "coconut flour", "corn flour", "potato flour",
    "tapioca flour", "chickpea flour", "garbanzo flour", "buckwheat flour", "rice noodle",
    "rice pasta", "rice cracker", "gluten-free", "gluten free", "ginger ale", "root beer",
    "ginger beer",
}  # fmt: skip


class _Matcher:
    def __init__(self, keywords: set[str], exceptions: set[str]) -> None:
        self._keywords = keyword_pattern(keywords)
        self._exceptions = keyword_pattern(exceptions)

    def any(self, items: list[str]) -> bool:
        return any(self._keywords.search(self._exceptions.sub(" ", item)) for item in items)


_MEAT = _Matcher(MEAT, MEAT_EXCEPTIONS)
_ANIMAL = _Matcher(ANIMAL_PRODUCTS, ANIMAL_EXCEPTIONS)
_GLUTEN = _Matcher(GLUTEN, GLUTEN_EXCEPTIONS)


def diet_tags(ner: list[str], ingredients: list[str]) -> list[str]:
    items = [normalize(item) for item in [*ner, *ingredients]]
    tags = []
    if not _MEAT.any(items):
        tags.append("vegetarian")
        if not _ANIMAL.any(items):
            tags.append("vegan")
    if not _GLUTEN.any(items):
        tags.append("gluten_free")
    return tags
