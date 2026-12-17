"""Tag cuisine with keyword scores: 2 points per title keyword, 1 per matching NER item."""

from tastyai.data.text import keyword_pattern, normalize

OTHER = "other"
MIN_SCORE = 2

KEYWORDS: dict[str, set[str]] = {
    "italian": {
        "italian", "lasagna", "lasagne", "spaghetti", "parmesan", "parmigiana", "risotto",
        "pesto", "marinara", "alfredo", "carbonara", "bruschetta", "tiramisu", "cacciatore",
        "piccata", "marsala", "gnocchi", "ravioli", "tortellini", "manicotti", "ziti",
        "minestrone", "focaccia", "polenta", "frittata", "cannoli", "biscotti", "panna cotta",
        "scampi", "calzone", "stromboli", "pizza", "fettuccine", "linguine", "penne",
        "mozzarella", "ricotta", "prosciutto", "pancetta", "basil", "oregano", "provolone",
        "romano cheese", "balsamic vinegar", "mascarpone", "italian seasoning",
    },
    "mexican": {
        "mexican", "taco", "burrito", "enchilada", "quesadilla", "fajita", "salsa",
        "guacamole", "tamale", "nacho", "jalapeno", "chipotle", "tortilla", "cilantro",
        "tex-mex", "pico de gallo", "chorizo", "refried beans", "queso", "ancho", "poblano",
        "taquito", "chimichanga", "mole", "masa", "cotija", "ranchero", "tostada", "churro",
        "taco seasoning", "green chiles", "picante sauce",
    },
    "asian": {
        "asian", "chinese", "japanese", "thai", "korean", "vietnamese", "soy sauce",
        "teriyaki", "stir fry", "stir-fry", "wok", "sesame oil", "hoisin", "oyster sauce",
        "fish sauce", "rice vinegar", "mirin", "sake", "miso", "tofu", "bok choy", "sushi",
        "wonton", "egg roll", "spring roll", "chow mein", "lo mein", "fried rice", "pad thai",
        "kung pao", "sweet and sour", "szechuan", "sichuan", "kimchi", "ramen", "udon",
        "sriracha", "five spice", "lemongrass", "bean sprouts", "water chestnuts",
        "gochujang", "tempura", "bulgogi", "pho", "wasabi", "sesame seeds",
    },
    "indian": {
        "indian", "curry", "garam masala", "masala", "tikka", "tandoori", "korma",
        "vindaloo", "biryani", "dal", "dhal", "naan", "chutney", "paneer", "samosa",
        "turmeric", "cardamom", "ghee", "chana", "aloo", "raita", "pakora", "lassi",
        "fenugreek", "curry powder",
    },
    "french": {
        "french", "quiche", "crepe", "souffle", "ratatouille", "bourguignon", "coq au vin",
        "bouillabaisse", "gratin", "croissant", "brioche", "bechamel", "hollandaise",
        "bearnaise", "dijon", "gruyere", "brie", "tarragon", "creme brulee", "eclair",
        "madeleine", "cassoulet", "nicoise", "provencal", "herbes de provence",
        "vichyssoise", "croque", "galette", "tarte", "consomme", "fricassee", "meuniere",
        "beurre blanc", "profiterole", "creme fraiche", "cognac", "dijon mustard",
    },
    "mediterranean": {
        "mediterranean", "greek", "hummus", "falafel", "tzatziki", "feta", "kalamata",
        "gyro", "souvlaki", "moussaka", "spanakopita", "tabbouleh", "tahini", "pita",
        "baba ganoush", "dolma", "baklava", "chickpea", "garbanzo", "za'atar", "sumac",
        "paella", "tapenade", "halloumi", "shakshuka", "lebanese", "moroccan", "spanish",
        "gazpacho", "harissa", "couscous", "orzo", "phyllo",
    },
    "american": {
        "american", "southern", "casserole", "meatloaf", "barbecue", "bbq", "burger",
        "hamburger", "cornbread", "mac and cheese", "macaroni and cheese", "pot roast",
        "sloppy joe", "coleslaw", "chowder", "gumbo", "jambalaya", "cajun", "creole",
        "pancake", "waffle", "brownie", "cheesecake", "cobbler", "pot pie", "hot dog",
        "buffalo", "ranch", "fried chicken", "chili", "pecan pie", "pumpkin pie",
        "buttermilk", "ketchup", "velveeta", "cream of mushroom soup",
        "cream of chicken soup", "jello", "jell-o", "marshmallow", "cool whip", "bisquick",
        "grits", "hush puppies", "fudge", "graham cracker",
    },
}  # fmt: skip

CUISINES = tuple(KEYWORDS)
_PATTERNS = {cuisine: keyword_pattern(words) for cuisine, words in KEYWORDS.items()}


def tag_cuisine(title: str, ner: list[str]) -> str:
    title_text = normalize(title)
    items = [normalize(item) for item in ner]

    scores: dict[str, int] = {}
    in_title: set[str] = set()
    for cuisine, pattern in _PATTERNS.items():
        title_hits = {m.group(0) for m in pattern.finditer(title_text)}
        ner_hits = sum(1 for item in items if pattern.search(item))
        scores[cuisine] = 2 * len(title_hits) + ner_hits
        if title_hits:
            in_title.add(cuisine)

    best = max(scores.values())
    if best < MIN_SCORE:
        return OTHER
    top = [c for c, s in scores.items() if s == best]
    if len(top) == 1:
        return top[0]
    top_in_title = [c for c in top if c in in_title]
    return top_in_title[0] if len(top_in_title) == 1 else OTHER
