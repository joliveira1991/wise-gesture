from dataclasses import replace
import os

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import models, schemas
from .db import get_db
from .providers import BraveDiscovery, OpenAIRanker, ProductEnricher, ProviderError, allowed_url, clean_text, format_price, https_url, retailer_domains, price_eur

app = FastAPI(title="Wise Gesture")
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1"])
app.add_middleware(
    CORSMiddleware,
    allow_origins=[os.getenv("PORTAL_ORIGIN", "http://localhost:8080")],
    allow_methods=["GET", "POST", "PUT", "PATCH"],
    allow_headers=["Content-Type"],
)


@app.middleware("http")
async def check_origin(request: Request, call_next):
    origin = request.headers.get("origin")
    allowed = {
        os.getenv("PORTAL_ORIGIN", "http://localhost:8080"),
        "http://127.0.0.1:8080",
        "http://localhost:8000",
        "http://127.0.0.1:8000",
    }
    if origin and origin not in allowed:
        return JSONResponse(status_code=403, content={"detail": "Origin not allowed"})
    return await call_next(request)
discovery = BraveDiscovery()
ranker = OpenAIRanker()
enricher = ProductEnricher()


def get_person(db: Session, person_id: int) -> models.Person:
    person = db.get(models.Person, person_id)
    if not person:
        raise HTTPException(404, "Person not found")
    return person


def get_occasion(db: Session, occasion_id: int) -> models.Occasion:
    occasion = db.get(models.Occasion, occasion_id)
    if not occasion:
        raise HTTPException(404, "Occasion not found")
    return occasion


def require_open(occasion: models.Occasion):
    if occasion.completed:
        raise HTTPException(409, "This occasion is completed and cannot be changed.")


@app.get("/api/health")
def health(db: Session = Depends(get_db)):
    db.execute(select(1))
    return {"status": "ok"}


@app.get("/api/people", response_model=list[schemas.PersonOut])
def list_people(db: Session = Depends(get_db)):
    return db.scalars(select(models.Person).order_by(models.Person.id)).all()


@app.post("/api/people", response_model=schemas.PersonOut, status_code=201)
def create_person(body: schemas.PersonInput, db: Session = Depends(get_db)):
    person = models.Person(**body.model_dump())
    db.add(person)
    db.commit()
    return person


@app.put("/api/people/{person_id}", response_model=schemas.PersonOut)
def update_person(person_id: int, body: schemas.PersonInput, db: Session = Depends(get_db)):
    person = get_person(db, person_id)
    for key, value in body.model_dump().items():
        setattr(person, key, value)
    db.commit()
    return person


@app.get("/api/occasions", response_model=list[schemas.OccasionOut])
def list_occasions(db: Session = Depends(get_db)):
    return db.scalars(select(models.Occasion).order_by(models.Occasion.id.desc())).all()


@app.post("/api/occasions", response_model=schemas.OccasionOut, status_code=201)
def create_occasion(body: schemas.OccasionInput, db: Session = Depends(get_db)):
    get_person(db, body.person_id)
    data = body.model_dump()
    data["date"] = body.date.isoformat() if body.date else None
    occasion = models.Occasion(**data)
    db.add(occasion)
    db.commit()
    return occasion


@app.post("/api/occasions/{occasion_id}/complete", response_model=schemas.OccasionOut)
def complete_occasion(occasion_id: int, db: Session = Depends(get_db)):
    occasion = get_occasion(db, occasion_id)
    occasion.completed = True
    db.commit()
    return occasion


@app.get("/api/occasions/{occasion_id}/gifts", response_model=list[schemas.GiftOut])
def list_gifts(occasion_id: int, db: Session = Depends(get_db)):
    get_occasion(db, occasion_id)
    return db.scalars(select(models.Gift).where(models.Gift.occasion_id == occasion_id).order_by(models.Gift.id)).all()


@app.post("/api/occasions/{occasion_id}/gifts", response_model=schemas.GiftOut, status_code=201)
def add_gift(occasion_id: int, body: schemas.GiftInput, db: Session = Depends(get_db)):
    require_open(get_occasion(db, occasion_id))
    candidate = db.get(models.Candidate, body.candidate_id)
    if not candidate or candidate.occasion_id != occasion_id:
        raise HTTPException(404, "Suggestion not found for this occasion")
    if db.scalar(select(models.Gift).where(models.Gift.occasion_id == occasion_id, models.Gift.candidate_id == candidate.id)):
        raise HTTPException(409, "Suggestion is already in the gift list")
    gift = models.Gift(occasion_id=occasion_id, candidate_id=candidate.id)
    db.add(gift)
    db.commit()
    return gift


LINK_ERROR = "Use an https link from one of your retailer domains or an Amazon store."


@app.post("/api/product-preview")
async def product_preview(body: schemas.PreviewInput):
    url = body.url.strip()
    if not allowed_url(url, retailer_domains(), True):
        raise HTTPException(422, LINK_ERROR)
    product = await enricher.preview(url, retailer_domains(), True)
    if not product:
        return {"found": False, "url": url, "title": None, "price": None, "image_url": None}
    return {"found": True, "url": url, "title": product.title, "price": product.price, "image_url": product.image_url}


@app.post("/api/occasions/{occasion_id}/gifts/from-url", response_model=schemas.GiftOut, status_code=201)
def add_gift_from_url(occasion_id: int, body: schemas.GiftFromUrlInput, db: Session = Depends(get_db)):
    require_open(get_occasion(db, occasion_id))
    url = body.url.strip()
    if not allowed_url(url, retailer_domains(), True):
        raise HTTPException(422, LINK_ERROR)
    title = clean_text(body.title, 300)
    if not title:
        raise HTTPException(422, "Enter a product name.")
    price = clean_text(body.price, 40) or None
    price = (format_price(price, "EUR") or price) if price else None
    candidate = db.scalar(select(models.Candidate).where(models.Candidate.occasion_id == occasion_id, models.Candidate.url == url))
    if not candidate:
        candidate = models.Candidate(occasion_id=occasion_id, title=title, url=url, image_url=https_url(body.image_url), price=price)
        db.add(candidate)
        db.flush()
    elif db.scalar(select(models.Gift).where(models.Gift.occasion_id == occasion_id, models.Gift.candidate_id == candidate.id)):
        raise HTTPException(409, "This product is already in the gift list")
    gift = models.Gift(occasion_id=occasion_id, candidate_id=candidate.id)
    db.add(gift)
    db.commit()
    return gift


@app.patch("/api/occasions/{occasion_id}/gifts/{gift_id}", response_model=schemas.GiftOut)
def update_gift(occasion_id: int, gift_id: int, body: schemas.PurchasedInput, db: Session = Depends(get_db)):
    require_open(get_occasion(db, occasion_id))
    gift = db.get(models.Gift, gift_id)
    if not gift or gift.occasion_id != occasion_id:
        raise HTTPException(404, "Gift not found")
    gift.purchased = body.purchased
    db.commit()
    return gift


@app.delete("/api/occasions/{occasion_id}/gifts/{gift_id}")
def remove_gift(occasion_id: int, gift_id: int, db: Session = Depends(get_db)):
    require_open(get_occasion(db, occasion_id))
    gift = db.get(models.Gift, gift_id)
    if not gift or gift.occasion_id != occasion_id:
        raise HTTPException(404, "Gift not found")
    db.delete(gift)
    db.commit()
    return {"removed": True}


@app.post("/api/occasions/{occasion_id}/search")
async def search(occasion_id: int, body: schemas.SearchInput, db: Session = Depends(get_db)):
    occasion = get_occasion(db, occasion_id)
    require_open(occasion)
    person = get_person(db, occasion.person_id)
    focus = clean_text(body.focus, 200) or None
    # A focused search uses only the user's request, not the profile's likes and brands.
    preferences, brands = ([], []) if focus else (person.preferences, person.brands)
    terms = [focus] if focus else [*person.preferences, *person.brands]
    if not terms:
        raise HTTPException(422, "Add at least one preference or brand before searching.")
    previous = set(db.scalars(select(models.Candidate.url).where(models.Candidate.occasion_id == occasion_id)).all())
    try:
        domains = retailer_domains()
        budget_eur = occasion.budget_cents / 100 if occasion.budget_cents else None
        # Concrete product ideas steer Brave toward individual product pages instead of category pages.
        extra = {"focus": focus} if focus else {}
        ideas = await ranker.ideas(preferences, brands, person.age, budget_eur, **extra)
        found = await discovery.search(ideas or terms, body.include_amazon, previous)
        # Defend the port boundary as well as the provider implementation.
        candidates = []
        seen = set(previous)
        for item in found:
            if item.url not in seen and allowed_url(item.url, domains, body.include_amazon):
                candidates.append(item)
                seen.add(item.url)
        candidates = [p for p in await enricher.enrich(candidates[:60], domains, body.include_amazon) if p.is_product is not False]
        if budget_eur:
            # Only suggest items with a verified price within budget; a guessed price is not good enough.
            priced = []
            for p in candidates:
                known = price_eur(p.price) or price_eur(p.description) or price_eur(p.title)
                if known is not None and known <= budget_eur:
                    priced.append(p if p.price else replace(p, price=f"{known:.2f}".replace(".", ",") + " €"))
            candidates = priced
        indices = await ranker.rank(preferences, brands, candidates, person.age, budget_eur, **extra)
        if any(type(i) is not int or i < 0 or i >= len(candidates) for i in indices):
            raise ProviderError("OpenAI returned invalid candidate references.")
        db.refresh(occasion, with_for_update=True)
        require_open(occasion)
        selected = []
        for i in dict.fromkeys(indices):
            product = candidates[i]
            if len(selected) == 10:
                break
            if not allowed_url(product.url, domains, body.include_amazon):
                continue
            candidate = models.Candidate(
                occasion_id=occasion_id, title=product.title, url=product.url, image_url=product.image_url, price=product.price,
            )
            db.add(candidate)
            selected.append(candidate)
        db.commit()
    except ProviderError as exc:
        raise HTTPException(502, str(exc)) from exc
    return {
        "results": [schemas.CandidateOut.model_validate(item).model_dump() for item in selected],
        "message": f"Found {len(selected)} of 10 suitable new sourced suggestions." if len(selected) < 10 else None,
    }
