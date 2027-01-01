import io
from datetime import date, datetime, timezone
from types import SimpleNamespace

import pytest
from PIL import Image

from pipeline import files, gather, nexscope, products, scoring

CONFIG = files.load_yaml("config.yaml")
NOW = datetime.now(timezone.utc).timestamp() * 1000


def charge(credit, status="CHARGED", when=NOW):
    return {"createTime": str(int(when)), "chargedCredit": credit, "chargeStatus": status}


@pytest.fixture
def service(monkeypatch, tmp_path):
    """A stand-in for Nexscope. Nothing here touches the network."""
    state = SimpleNamespace(records=[], answers=[], posts=0)

    def get(url, headers, params, timeout):
        page, size = params["pageNum"], params["pageSize"]
        rows = state.records[(page - 1) * size: page * size]
        pages = max(1, -(-len(state.records) // size))
        body = {"code": 0, "data": {"calls": {"records": rows, "current": str(page), "pages": str(pages)}}}
        return SimpleNamespace(ok=True, status_code=200, json=lambda: body)

    def post(url, headers, json, timeout):
        state.posts += 1
        answer = state.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return SimpleNamespace(json=lambda: answer)

    monkeypatch.setenv("NEXSCOPE_API_KEY", "test")
    monkeypatch.setattr(nexscope.requests, "get", get)
    monkeypatch.setattr(nexscope.requests, "post", post)
    state.client = nexscope.Nexscope(CONFIG, tmp_path, say=lambda t: None, wait=lambda s: None)
    return state


OK = {"code": 0, "data": {"products": [{"productId": "1"}]}}


def test_weekly_limit_is_one_dollar(service):
    assert service.client.limit == pytest.approx(1000)


def test_no_call_starts_unless_the_worst_case_fits(service):
    service.records, service.answers = [charge("870")], [OK]
    with pytest.raises(nexscope.BudgetReached):
        service.client.call("x", {})
    assert service.posts == 0
    service.records = [charge("869")]
    assert service.client.call("x", {}) == [{"productId": "1"}]


def test_spending_counts_every_page_this_week_only_and_unconfirmed_at_worst_case(service):
    service.records = [charge("1")] * 150 + [charge(None, "PENDING"), charge(None, "NOT_CHARGED"),
                                             charge("500", when=NOW - 8 * 86400_000)]
    assert service.client.spent() == 150 + CONFIG["research"]["max_credits_per_call"]


def test_saved_answers_are_not_paid_for_again(service):
    service.answers = [OK]
    assert service.client.call("x", {"a": 1}) == service.client.call("x", {"a": 1})
    assert service.posts == 1


def test_busy_is_retried_but_an_unclear_answer_is_not(service):
    service.answers = [{"code": 13013}, {"code": 13007, "msg": "please try again later"}, OK]
    assert service.client.call("x", {}) and service.posts == 3
    service.answers = [nexscope.requests.Timeout(), OK]
    with pytest.raises(nexscope.CallFailed):
        service.client.call("y", {})
    assert service.posts == 4


def item(**kw):
    return {"productId": "1729553403015566270", "title": "Crocs Women's Clog", "categoryName": "鞋靴 -> 女鞋 -> x",
            "totalSale30dCnt": 300, "totalSale60dCnt": 500, "firstCrawlDt": "20260712", "lastCrawlDt": "20261231",
            "minPrice": 45, "productRating": "4.7", "productCommissionRate": 0.1, "totalIflCnt": 90, **kw}


def test_row_uses_real_numbers_and_leaves_gaps_blank():
    row = gather.to_row(item(), "Crocs")
    assert (row["growth_pct"], row["commission_pct"], row["launch_date"]) == (50.0, 10.0, "2026-07-12")
    row = gather.to_row(item(productCommissionRate=0, productRating="0.0"), "Crocs")
    assert row["commission_pct"] == "" and row["rating"] == ""
    assert products.clean(row, CONFIG["categories"])["id"] == "1729553403015566270"


@pytest.mark.parametrize("kw", [dict(totalSale60dCnt=320), dict(firstCrawlDt="20261120"), dict(totalSale60dCnt=None)])
def test_growth_is_unknown_when_it_would_mislead(kw):
    assert gather.growth(item(**kw)) == ""


@pytest.mark.parametrize("title,ok", [("Clog for Women", True), ("Women’s and Men’s Clog", True), ("Slip On", True),
                                      ("Men's Slip On", False), ("Boots for Men", False)])
def test_mens_shoes_are_dropped(title, ok):
    assert (gather.category(item(title=title)) == "womens_shoes") is ok


def test_photos_come_only_from_nexscopes_server(tmp_path, monkeypatch):
    asked, photo = [], io.BytesIO()
    Image.new("RGB", (9, 9)).save(photo, "WEBP")
    monkeypatch.setattr(gather.requests, "get",
                        lambda u, timeout: asked.append(u) or SimpleNamespace(ok=True, content=photo.getvalue()))
    good = "https://agent-files.linkfox.com/1.jpg"
    assert gather.images({"imageUrl": good}) == [good]
    assert gather.save_photos([good, "https://p16.ttcdn-us.com/3.jpg", "https://evillinkfox.com/4.jpg"], tmp_path) == 1
    assert asked == [good] and Image.open(tmp_path / "01.jpg").format == "JPEG"


def test_single_record_answers_are_kept_whole(service):
    service.answers = [{"code": 0, "data": {"sellerName": "HeyDude", "shopIdentityLabel": "OFFICIAL SHOP", "columns": [{}]}}]
    shop = service.client.call("tiktok-seller-detail", {})[0]
    assert gather.shop_label(shop) == "HeyDude (Nexscope badge: OFFICIAL SHOP)"
    assert service.client.call("tiktok-seller-detail", {}) == [shop] and service.posts == 1


def test_shops_found_before_the_limit_are_kept():
    class Client:
        def call(self, skill, body):
            if body == {"productIds": ["2"]}:
                raise nexscope.BudgetReached("stopped")
            return [{"sellerId": "9", "sellerName": "HeyDude"}]
    notes = []
    assert list(gather.shops_of(Client(), ["1", "2", "3"], notes)) == ["1"] and len(notes) == 1


def test_budget_stop_keeps_what_was_found():
    class Client:
        calls = 0

        def call(self, skill, body):
            self.calls += 1
            if self.calls > 1:
                raise nexscope.BudgetReached("stopped at 900 of 1000 credits")
            return [item(), item(title="Unrelated clog")]
    data = {"brands": [{"name": "Crocs", "status": "unverified"}, {"name": "HEYDUDE", "status": "unverified"}]}
    rows, notes = gather.gather(Client(), data, CONFIG, date(2027, 1, 1))
    assert len(rows) == 1 and "incomplete" in notes[0]


def test_apostrophes_do_not_hide_excluded_words():
    p = products.clean(gather.to_row(item(title="Knock’off Women’s Clog"), "Crocs"), CONFIG["categories"])
    assert scoring.exclusion(p, CONFIG)


def test_new_brands_must_be_named_in_the_product_title():
    titles = {"1": "ReneChristine Heels for Women", "2": "Trendy Heels for Women"}
    sellers = {"1": "ReneChristine SHOP", "2": "MoetYang01"}

    class Client:
        def call(self, skill, body):
            if skill == "tiktok-product-search":
                return [item(productId=i, title=t) for i, t in titles.items()] if "shoes" in body["keyword"] else []
            return [{"sellerId": body["productIds"][0]}] if "productIds" in body else [{"sellerName": sellers[body["sellerId"]]}]
    rows = gather.new_brand_rows(Client(), {"brands": []}, CONFIG, date(2027, 1, 1), [])
    assert [r["brand"] for r in rows] == ["ReneChristine"]


def test_searches_leave_enough_for_every_picks_details(service):
    service.client.reserve = CONFIG["shortlist_size"] * CONFIG["research"]["credits_per_pick"]
    room = 1000 - CONFIG["research"]["max_credits_per_call"]
    service.records, service.answers = [charge(str(room - service.client.reserve + 1))], [OK]
    with pytest.raises(nexscope.BudgetReached, match="shop details"):
        service.client.call("x", {})
    # Worst normal case: one more 30-product search, then two 10-credit lookups per pick.
    assert room - service.client.reserve + 29 + (2 * CONFIG["shortlist_size"] - 1) * 10 <= room
    service.client.reserve = 0
    assert service.client.call("x", {})


@pytest.mark.parametrize("title", ["LOVEVOOK M-ystery Box Tote Bag", "Handbag Mystery Bag", "Blind Box Purse"])
def test_mystery_boxes_are_left_out(title):
    p = products.clean(gather.to_row(item(title=title), "LOVEVOOK"), CONFIG["categories"])
    assert "mystery box" in scoring.exclusion(p, CONFIG)
