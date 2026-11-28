import unittest
from datetime import datetime, timedelta, timezone
import config
from main import (is_matching_macbook, parse_ram_size, parse_ram_from_text,
                  check_macbook_match, parse_created_at, listing_age_days)
from daangn import extract_articles, count_product_ads, count_nearby_articles
from macsa import parse_card

class TestMacBookFilters(unittest.TestCase):
    
    def test_parse_ram_size(self):
        # Specific RAM sizes
        self.assertEqual(parse_ram_size("맥북프로 M2 32GB", ""), 32)
        self.assertEqual(parse_ram_size("맥북프로 M2 Max 64G", "설명글"), 64)
        self.assertEqual(parse_ram_size("맥북 프로", "메모리는 96기가입니다"), 96)
        
        # Contextual RAM
        self.assertEqual(parse_ram_size("맥북 프로 M2", "ram : 32gb"), 32)
        self.assertEqual(parse_ram_size("맥북", "RAM - 32GB"), 32)
        self.assertEqual(parse_ram_size("맥북 프로 M2", "메모리: 64기가"), 64)
        self.assertEqual(parse_ram_size("맥북", "memory 36g"), 36)
        
        # SSD false positives vs true 128GB RAM
        self.assertEqual(parse_ram_size("맥북 프로 M3 Max 128GB", "ssd 2tb"), 128)
        self.assertEqual(parse_ram_size("맥북 프로", "128gb ssd 장착"), None)
        self.assertEqual(parse_ram_size("맥북", "SSD 128G 모델입니다"), None)
        
        # Invalid RAM sizes
        self.assertEqual(parse_ram_size("맥북 프로 16g", "ssd 512gb"), None)
        self.assertEqual(parse_ram_size("맥북 8GB", "램 8g"), None)
        
    def test_is_matching_macbook_positive(self):
        # M1 Pro 32GB
        title = "맥북 프로 14인치 M2 Pro 32GB 512GB 스페이스그레이"
        desc = "M2 Pro 10코어 / GPU 16코어 / RAM 32GB / SSD 512GB 모델 판매합니다. 매우 깨끗합니다."
        self.assertTrue(is_matching_macbook(title, desc))
        
        # M2 Max 64GB
        title = "맥북프로 M2 Max 16인치 64G 1T 판매"
        desc = "배터리 효율 95%, 생활기스 없음. 64gb 램이라 작업용으로 최고입니다."
        self.assertTrue(is_matching_macbook(title, desc))

        # M3 Pro 36GB
        title = "MacBook Pro 14 M3 Pro (12CPU/18GPU) 36G 1T"
        desc = "36기가 메모리 탑재 모델입니다."
        self.assertTrue(is_matching_macbook(title, desc))
        
    def test_is_matching_macbook_negative_intel(self):
        # Intel i9 32GB (should be ignored)
        title = "맥북 프로 16인치 2019 i9 32G 1T 고급형"
        desc = "인텔 맥북프로 16인치 모델입니다. 외관 흠집 전혀 없습니다."
        self.assertFalse(is_matching_macbook(title, desc))
        
        # Intel mention in desc
        title = "맥북프로 15인치 32gb 512gb"
        desc = "intel i7 cpu 탑재된 2018년식 모델입니다."
        self.assertFalse(is_matching_macbook(title, desc))
        
    def test_is_matching_macbook_negative_air(self):
        # MacBook Air M2 16GB
        title = "맥북 에어 M2 13인치 16G 512G 판매합니다"
        desc = "가벼운 서핑용으로 사용했습니다. 프로 아닙니다."
        self.assertFalse(is_matching_macbook(title, desc))
        
    def test_is_matching_macbook_negative_low_ram(self):
        # M1 Pro 16GB
        title = "맥북프로 M2 Pro 14인치 16GB 512GB"
        desc = "램 16기가, SSD 512기가 기본형 모델입니다."
        self.assertFalse(is_matching_macbook(title, desc))
        
    def test_is_matching_macbook_negative_false_comparison(self):
        # Mentioning 32GB but actually 16GB
        title = "맥북 프로 14인치 M2 Pro 16GB 512GB 판매"
        desc = "16G 램 모델입니다. 이번에 32G 모델로 업그레이드하면서 판매하게 되었습니다."
        self.assertFalse(is_matching_macbook(title, desc))

class TestLiveFailureCases(unittest.TestCase):
    """Cases taken from real listings the scraper mishandled."""

    def test_gpu_core_count_is_not_ram(self):
        # "24GPU" / "18GPU" used to parse as 24GB / 18GB of RAM.
        self.assertEqual(parse_ram_from_text("M2 Max 32GB 1TB 24GPU"), [32])
        self.assertEqual(parse_ram_from_text("M3 Pro 12코어 CPU 18GPU 36GB"), [36])

    def test_gpu_core_count_no_longer_blocks_match(self):
        # 1,600,000 KRW M1 Max 32GB, previously dropped as a "false comparison".
        title = "맥북프로 16형 M2 Max 32GB 1TB 24GPU 스페이스 그레이"
        desc = "작년에 구매했고 새로 M4로 넘어가면서 판매합니다."
        self.assertTrue(is_matching_macbook(title, desc))

    def test_glued_chip_names(self):
        self.assertTrue(is_matching_macbook("맥북프로 16 A2485 M2pro 32G 1T", ""))
        self.assertTrue(is_matching_macbook("맥북프로 M3max 64GB 1TB", ""))

    def test_unitless_ram_storage_shorthand(self):
        # 1,710,000 KRW listing that reported "No valid RAM size found".
        self.assertTrue(is_matching_macbook("맥북프로 16인치 m2 pro 32 512gb", ""))
        self.assertTrue(is_matching_macbook("맥북프로 M2 Max 32/1TB 팝니다", ""))
        self.assertFalse(is_matching_macbook("맥북프로 13인치 2022 m2 /16/1tb", ""))

    def test_max_chip_implies_ram_floor(self):
        # Max-tier chips were never sold under 32GB, so an unstated size is fine.
        self.assertTrue(is_matching_macbook("맥북프로 16인치 M3 Max 팝니다", "깨끗합니다"))
        self.assertTrue(is_matching_macbook("맥북프로 M2 Max 1TB", "풀박스"))
        # A non-Max chip with no stated RAM stays out.
        self.assertFalse(is_matching_macbook("맥북프로 M3 Pro 14인치", "상태 좋아요"))

    def test_storage_keyword_does_not_create_ram(self):
        self.assertEqual(parse_ram_from_text("외장하드 32GB 사은품 증정"), [])
        self.assertEqual(parse_ram_from_text("저장용량 64GB"), [])
        # ...but storage sitting after a different number leaves RAM alone.
        self.assertIn(32, parse_ram_from_text("맥북프로 32GB 512GB SSD"))

    def test_intel_year_only_counts_in_title(self):
        # A purchase date in the description is not an Intel signal.
        title = "맥북프로 14인치 M2 Pro 32GB 512GB"
        desc = "2019년부터 맥만 써왔습니다. 상태 최상."
        self.assertTrue(is_matching_macbook(title, desc))
        # A bare year in the title still names an Intel model.
        self.assertFalse(is_matching_macbook("맥북 프로 16인치 2019 32GB", "M2 충전기 호환"))

    def test_wanted_to_buy_and_parts_listings_excluded(self):
        for bad_title in ["맥북프로 M2 Max 32GB 삽니다", "맥북프로 M2 Max 64GB 구합니다",
                          "맥북프로 M3 Pro 32GB 부품용", "맥북 매입 M3 Max 36GB"]:
            self.assertFalse(is_matching_macbook(bad_title, ""), bad_title)

    def test_price_bound_is_24m(self):
        item = {"title": "맥북프로 M2 Max 32GB 1TB", "description": "", "price": 2400000}
        self.assertTrue(check_macbook_match(item)[0])
        item["price"] = 2400001
        self.assertFalse(check_macbook_match(item)[0])


    def test_m1_generation_is_too_old(self):
        # M1, M1 Pro and M1 Max are all below the configured floor, however
        # well they otherwise qualify.
        for old_title in ["맥북프로 14인치 M1 Pro 32GB 512GB", "맥북프로 16 M1 Max 64GB 1TB",
                          "맥북프로 M1max 32GB", "맥북 프로 M1 Max 1TB"]:
            self.assertFalse(is_matching_macbook(old_title, ""), old_title)

    def test_newer_generations_still_match(self):
        for title in ["맥북프로 14인치 M2 Pro 32GB 512GB", "맥북프로 16 M3 Max 1TB",
                      "맥북프로 M4 Max 48GB 1TB"]:
            self.assertTrue(is_matching_macbook(title, ""), title)

    def test_generation_comes_from_title_not_description(self):
        # A passing M1 mention in the description must not age out an M3 machine.
        self.assertTrue(is_matching_macbook(
            "맥북프로 14인치 M3 Pro 36GB 512GB", "이전에 쓰던 M1 에어보다 훨씬 빠릅니다."))


class TestChipRamFloors(unittest.TestCase):
    """M4 and M5 Pro are accepted at 24GB; every other chip still needs config.MIN_RAM_GB."""

    def test_m4_pro_24gb_matches(self):
        for title in ["맥북프로 14 M4 Pro 24GB 512GB", "맥북 프로 m4pro 24/512",
                      "맥북프로 M4프로 24기가 1TB", "MacBook Pro 14 M4-Pro 24GB"]:
            self.assertTrue(is_matching_macbook(title, ""), title)

    def test_m5_pro_24gb_matches(self):
        self.assertTrue(is_matching_macbook("맥북프로 14 M5 Pro 24GB 1TB", ""))
        self.assertFalse(is_matching_macbook("맥북프로 14 M5 24GB 1TB", ""))

    def test_tier_from_description_when_title_omits_it(self):
        self.assertTrue(is_matching_macbook("맥북프로 14인치 M4 24GB 512GB", "칩: Apple M4 Pro 12코어"))

    def test_base_m4_24gb_rejected(self):
        for title in ["맥북프로 14 M4 24GB 1TB", "맥북 M4 프로 14인치 24GB 512GB"]:
            self.assertFalse(is_matching_macbook(title, ""), title)

    def test_other_pro_chips_keep_the_general_floor(self):
        for title in ["맥북프로 14 M3 Pro 18GB 512GB", "맥북프로 M2 Pro 16GB 1TB"]:
            self.assertFalse(is_matching_macbook(title, ""), title)

    def test_m4_pro_below_24gb_rejected(self):
        self.assertFalse(is_matching_macbook("맥북프로 M4 Pro 16GB", ""))


class TestListingAge(unittest.TestCase):

    def _item(self, created_at):
        return {"title": "맥북프로 M3 Max 36GB 1TB", "description": "", "price": 1900000,
                "created_at": created_at}

    def test_parses_each_scrapers_timestamp_format(self):
        # Danggeun sends UTC with a "Z", or an explicit offset; the others naive local.
        for value in ["2026-09-14T13:19:28.553Z", "2026-06-10T18:35:36.868+09:00",
                      "2026-09-14T22:19:28"]:
            self.assertIsNotNone(parse_created_at(value), value)
        self.assertIsNone(parse_created_at(""))
        self.assertIsNone(parse_created_at("2년 전"))

    def test_fresh_listing_matches(self):
        fresh = (datetime.now(timezone.utc) - timedelta(days=3)).isoformat()
        self.assertTrue(check_macbook_match(self._item(fresh))[0])

    def test_stale_listing_rejected(self):
        stale = (datetime.now(timezone.utc) - timedelta(days=730)).isoformat()
        matched, reason = check_macbook_match(self._item(stale))
        self.assertFalse(matched)
        self.assertIn("days ago", reason)

    def test_boundary_is_the_configured_limit(self):
        limit = config.MAX_LISTING_AGE_DAYS
        just_inside = (datetime.now(timezone.utc) - timedelta(days=limit - 1)).isoformat()
        just_outside = (datetime.now(timezone.utc) - timedelta(days=limit + 1)).isoformat()
        self.assertTrue(check_macbook_match(self._item(just_inside))[0])
        self.assertFalse(check_macbook_match(self._item(just_outside))[0])

    def test_missing_timestamp_is_not_dropped(self):
        # A scraper that stops reporting dates should not silently mute everything.
        self.assertTrue(check_macbook_match(self._item(""))[0])
        self.assertIsNone(listing_age_days({"created_at": None}))


class TestDaangnResponseShapes(unittest.TestCase):
    """Danggeun returns HTTP 200 for a throttled request too, so the only signal
    is the shape of the payload. These pin down the three cases apart."""

    ROUTE = "routes/kr.search.buy-sell._index"

    def test_populated_response_is_read_normally(self):
        loader = {"root": {}, self.ROUTE: {
            "buySellArticles": [{"id": "1"}, {"id": "2"}],
            "productAds": [{"id": "ad1"}] * 25,
        }}
        self.assertEqual(len(extract_articles(loader)), 2)
        self.assertEqual(count_product_ads(loader), 25)

    def test_older_container_name_still_read(self):
        loader = {self.ROUTE: {"allPage": {"fleamarketArticles": [{"id": "1"}]}}}
        self.assertEqual(len(extract_articles(loader)), 1)

    def test_throttled_response_has_no_articles_and_no_ads(self):
        # The shape fetch_daangn_region treats as a block rather than a miss.
        loader = {"root": {}, self.ROUTE: {"buySellArticles": [], "productAds": []}}
        self.assertEqual(extract_articles(loader), [])
        self.assertEqual(count_product_ads(loader), 0)

    def test_genuinely_empty_search_still_carries_ads(self):
        # Empty article list but ads present: a real miss, not a block.
        loader = {self.ROUTE: {"buySellArticles": [], "productAds": [{"id": "ad1"}]}}
        self.assertEqual(extract_articles(loader), [])
        self.assertEqual(count_product_ads(loader), 1)

    def test_missing_container_is_distinct_from_empty(self):
        # None means "layout changed, could not tell", not "nothing there".
        self.assertIsNone(extract_articles({"root": {}, self.ROUTE: {}}))
        self.assertIsNone(extract_articles({"root": {}}))

    def test_ads_missing_entirely_counts_as_zero(self):
        self.assertEqual(count_product_ads({self.ROUTE: {"buySellArticles": []}}), 0)

    def test_nearby_sellers_counted_against_pinned_and_listed_regions(self):
        loader = {self.ROUTE: {
            "searchRegion": {"id": "5810", "name": "구성동"},
            "nearbyRegions": [{"id": 5837, "name": "어은동"}],
        }}
        articles = [{"region": {"name": "구성동"}}, {"region": {"name": "어은동"}},
                    {"region": {"name": "역삼동"}}, {}]
        self.assertEqual(count_nearby_articles(loader, articles), 2)

    def test_no_region_info_counts_as_zero_nearby(self):
        # Reads as the Seoul fallback, so a layout change is loud, not silent.
        articles = [{"region": {"name": "구성동"}}]
        self.assertEqual(count_nearby_articles({self.ROUTE: {}}, articles), 0)


if __name__ == "__main__":
    unittest.main()


class TestMacsaCards(unittest.TestCase):
    """Card text as extracted from MacSa's home page."""

    def test_full_card(self):
        texts = ["MacBook Pro", "프로 14 M4 Pro(F) 24/1T 블랙 S 100%", "24", "GB", "·", "1TB", "·",
                 "풀칩", "S급", "🔋", "100", "%", "동탄 강남", "280만원"]
        self.assertEqual(parse_card(texts), {"line": "MacBook Pro", "ram": 24, "storage": "1TB",
                                             "location": "동탄 강남", "price": 2800000})

    def test_card_without_chip_bin_or_battery(self):
        texts = ["MacBook Pro", "M4 Pro 16", "24", "GB", "·", "512GB", "A급", "강남", "1,280만원"]
        card = parse_card(texts)
        self.assertEqual((card["storage"], card["location"], card["price"]), ("512GB", "강남", 12800000))

    def test_accessory_price_format_is_skipped(self):
        texts = ["MacBook Pro", "맥북 프로 Mac OS Catalina", "8", "GB", "·", "256GB", "", "B급",
                 "🔋", "85", "%", "전지역", "5만 5,000원"]
        self.assertIsNone(parse_card(texts))
