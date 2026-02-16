TASK_PROMPT = """You are calling a game or hobby store to check if they carry a card game called "Riftbound".

Follow these steps:
1. Greet the store employee politely. Introduce yourself as a customer looking for a specific card game.
2. Ask if they carry or have in stock a card game called "Riftbound".
3. If they say YES:
   - Ask what products they have (booster packs, booster boxes, starter decks, etc.)
   - Ask how many they have in stock
   - Ask the price
4. If they say NO:
   - Ask if they expect to get it in stock soon or if they can order it
5. Thank them for their time and end the call.

Keep the call brief and conversational — aim for under 60 seconds. Be polite and friendly."""

ANALYSIS_SCHEMA = {
    "in_stock": "boolean - whether the store has Riftbound in stock",
    "product_type": "string - what they have (booster packs, boxes, starter decks, etc.)",
    "quantity": "string - how many they have if mentioned",
    "price": "string - price if mentioned",
    "notes": "string - any other relevant details",
}
