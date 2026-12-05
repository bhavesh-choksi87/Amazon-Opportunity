"""The eight starting categories from the brief, and how they map to Amazon.in root categories.

Amazon.in category names vary slightly over time, so the Keepa adapter matches these keywords
against the live root-category list rather than hard-coding category IDs.
"""

PREFERRED_CATEGORIES: dict[str, list[str]] = {
    "Home & Kitchen": ["home & kitchen"],
    "Home Organization": ["home & kitchen"],
    "Travel Accessories": ["bags, wallets", "luggage"],
    "Pet Supplies": ["pet supplies"],
    "Office & Stationery": ["office products", "stationery"],
    "Sports & Fitness": ["sports, fitness", "sports"],
    "Car Accessories": ["car & motorbike", "car"],
    "Lifestyle": ["home & kitchen", "clothing & accessories"],
}
