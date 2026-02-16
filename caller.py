import json
import os
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

import requests
from dotenv import load_dotenv
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from agent_prompt import ANALYSIS_SCHEMA, TASK_PROMPT
from models import CallResult, Store

load_dotenv()

API_KEY = os.getenv("BLAND_API_KEY")
FROM_NUMBER = os.getenv("BLAND_FROM_NUMBER")
BASE_URL = "https://api.bland.ai/v1"
TRANSCRIPT_POLL_INTERVAL = 3
POLL_INTERVAL = 10
POLL_TIMEOUT = 300

console = Console()


def load_stores(path: str = "stores.json") -> list[Store]:
    with open(path) as f:
        data = json.load(f)
    return [Store(**s) for s in data]


def dispatch_call(store: Store) -> CallResult:
    headers = {"Authorization": API_KEY}
    body = {
        "phone_number": store.phone,
        "task": TASK_PROMPT,
        "model": "base",
        "max_duration": 2,
        "record": True,
        "wait_for_greeting": True,
        "analysis_schema": ANALYSIS_SCHEMA,
        "metadata": {"store_name": store.name, "store_location": store.location},
    }
    if FROM_NUMBER:
        body["from"] = FROM_NUMBER
    resp = requests.post(f"{BASE_URL}/calls", json=body, headers=headers)
    resp.raise_for_status()
    call_id = resp.json().get("call_id")
    console.print(f"  [dim]Dispatched call to {store.name} → {call_id}[/dim]")
    return CallResult(store=store, call_id=call_id, status="dispatched")


def poll_call(call_id: str) -> dict:
    headers = {"Authorization": API_KEY}
    resp = requests.get(f"{BASE_URL}/calls/{call_id}", headers=headers)
    resp.raise_for_status()
    return resp.json()


def stream_transcript(result: CallResult) -> dict:
    """Poll a single call, streaming new transcript lines until it completes."""
    seen_count = 0
    start = time.time()
    store_label = f"[bold cyan]{result.store.name}[/bold cyan]"

    console.print(f"\n{store_label} — [dim]live transcript[/dim]")
    console.print("[dim]" + "─" * 50 + "[/dim]")

    while (time.time() - start) < POLL_TIMEOUT:
        data = poll_call(result.call_id)
        transcripts = data.get("transcripts") or []

        # Print any new transcript lines
        for entry in transcripts[seen_count:]:
            speaker = entry.get("user", "unknown")
            text = entry.get("text", "")
            if speaker in ("assistant", "agent"):
                console.print(f"  [blue]Agent:[/blue] {text}")
            elif speaker == "user":
                console.print(f"  [green]Store:[/green] {text}")
            else:
                console.print(f"  [dim]{speaker}:[/dim] {text}")
        seen_count = len(transcripts)

        status = data.get("status", "unknown")
        if status in ("completed", "failed", "error", "no-answer", "voicemail", "busy", "canceled"):
            console.print("[dim]" + "─" * 50 + "[/dim]")
            console.print(f"{store_label} — call {status}")
            return data

        time.sleep(TRANSCRIPT_POLL_INTERVAL)

    console.print(f"{store_label} — [yellow]timed out[/yellow]")
    return {"status": "timeout"}


def analyze_call(call_id: str) -> dict:
    """Call the analyze endpoint to extract structured data from the transcript."""
    headers = {"Authorization": API_KEY}
    body = {
        "goal": "Determine if the store has a card game called Riftbound in stock, and extract product details.",
        "questions": [
            ["Does the store have Riftbound in stock?", "boolean"],
            ["What type of product do they have (booster packs, boxes, starter decks, etc.)?", "string"],
            ["How many do they have in stock?", "string"],
            ["What is the price?", "string"],
            ["Any other relevant details mentioned?", "string"],
        ],
    }
    console.print(f"  [dim]Analyzing call transcript...[/dim]")
    resp = requests.post(f"{BASE_URL}/calls/{call_id}/analyze", json=body, headers=headers)
    if resp.status_code != 200:
        console.print(f"  [yellow]Analysis request failed: {resp.text}[/yellow]")
        return {}
    return resp.json()


def is_voicemail(data: dict) -> bool:
    """Detect if the call hit voicemail based on answered_by or transcript."""
    if data.get("answered_by") == "voicemail":
        return True
    transcript = data.get("concatenated_transcript", "").lower()
    return "voicemail" in transcript or "leave a message" in transcript or "record your message" in transcript


def parse_result(result: CallResult, data: dict):
    """Parse the final API response into a CallResult."""
    result.status = data.get("status", "timeout")

    if is_voicemail(data):
        result.status = "voicemail"
        result.notes = "Went to voicemail"
        return

    if result.status == "completed":
        analysis_resp = analyze_call(result.call_id)
        console.print(f"  [dim]Analysis response: {json.dumps(analysis_resp, default=str)}[/dim]")
        answers = analysis_resp.get("answers") or []

        if len(answers) >= 5:
            in_stock_raw = answers[0]
            if isinstance(in_stock_raw, bool):
                result.in_stock = in_stock_raw
            elif isinstance(in_stock_raw, str):
                result.in_stock = in_stock_raw.lower() in ("true", "yes")
            result.product_type = answers[1] if answers[1] else None
            result.quantity = answers[2] if answers[2] else None
            result.price = answers[3] if answers[3] else None
            result.notes = answers[4] if answers[4] else None

    concatenated = data.get("concatenated_transcript", "")
    if concatenated:
        result.transcript_summary = concatenated[:200]


def wait_for_results(results: list[CallResult]) -> list[CallResult]:
    for result in results:
        data = stream_transcript(result)
        parse_result(result, data)
    return results


def print_results(results: list[CallResult]):
    table = Table(title="Riftbound Stock Check Results")
    table.add_column("Store", style="bold")
    table.add_column("Location")
    table.add_column("Status")
    table.add_column("In Stock?")
    table.add_column("Product")
    table.add_column("Qty")
    table.add_column("Price")
    table.add_column("Notes")

    for r in results:
        if r.status != "completed":
            style = "yellow"
            stock_text = "N/A"
        elif r.in_stock:
            style = "green"
            stock_text = "Yes"
        elif r.in_stock is False:
            style = "red"
            stock_text = "No"
        else:
            style = "yellow"
            stock_text = "Unknown"

        table.add_row(
            r.store.name,
            r.store.location,
            r.status,
            f"[{style}]{stock_text}[/{style}]",
            r.product_type or "-",
            r.quantity or "-",
            r.price or "-",
            r.notes or "-",
        )

    console.print()
    console.print(table)


def main():
    if not API_KEY:
        console.print("[red]Error: BLAND_API_KEY not set in .env[/red]")
        return

    stores = load_stores()
    if not stores:
        console.print("[red]No stores found in stores.json[/red]")
        return

    console.print(f"\n[bold]Dispatching calls to {len(stores)} store(s)...[/bold]")

    results = []
    with ThreadPoolExecutor(max_workers=10) as pool:
        futures = {pool.submit(dispatch_call, s): s for s in stores}
        for future in as_completed(futures):
            try:
                results.append(future.result())
            except Exception as e:
                store = futures[future]
                console.print(f"  [red]Failed to dispatch call to {store.name}: {e}[/red]")
                results.append(CallResult(store=store, call_id="", status="dispatch_error"))

    active = [r for r in results if r.call_id]
    if active:
        console.print(f"\n[bold]Live transcript — polling every {TRANSCRIPT_POLL_INTERVAL}s[/bold]")
        wait_for_results(active)

    print_results(results)


if __name__ == "__main__":
    main()
