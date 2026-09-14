import unittest
from main import is_matching_macbook, parse_ram_size, parse_ram_from_text, check_macbook_match

class TestMacBookFilters(unittest.TestCase):
    
    def test_parse_ram_size(self):
        # Specific RAM sizes
        self.assertEqual(parse_ram_size("맥북프로 M1 32GB", ""), 32)
        self.assertEqual(parse_ram_size("맥북프로 M2 Max 64G", "설명글"), 64)
        self.assertEqual(parse_ram_size("맥북 프로", "메모리는 96기가입니다"), 96)
        
        # Contextual RAM
        self.assertEqual(parse_ram_size("맥북 프로 M1", "ram : 32gb"), 32)
        self.assertEqual(parse_ram_size("맥북", "RAM - 32GB"), 32)
        self.assertEqual(parse_ram_size("맥북 프로 M2", "메모리: 64기가"), 64)
        self.assertEqual(parse_ram_size("맥북", "memory 36g"), 36)
        
        # SSD false positives vs true 128GB RAM
        self.assertEqual(parse_ram_size("맥북 프로 M1 Max 128GB", "ssd 2tb"), 128)
        self.assertEqual(parse_ram_size("맥북 프로", "128gb ssd 장착"), None)
        self.assertEqual(parse_ram_size("맥북", "SSD 128G 모델입니다"), None)
        
        # Invalid RAM sizes
        self.assertEqual(parse_ram_size("맥북 프로 16g", "ssd 512gb"), None)
        self.assertEqual(parse_ram_size("맥북 8GB", "램 8g"), None)
        
    def test_is_matching_macbook_positive(self):
        # M1 Pro 32GB
        title = "맥북 프로 14인치 M1 Pro 32GB 512GB 스페이스그레이"
        desc = "M1 Pro 10코어 / GPU 16코어 / RAM 32GB / SSD 512GB 모델 판매합니다. 매우 깨끗합니다."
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
        title = "맥북프로 M1 Pro 14인치 16GB 512GB"
        desc = "램 16기가, SSD 512기가 기본형 모델입니다."
        self.assertFalse(is_matching_macbook(title, desc))
        
    def test_is_matching_macbook_negative_false_comparison(self):
        # Mentioning 32GB but actually 16GB
        title = "맥북 프로 14인치 M1 Pro 16GB 512GB 판매"
        desc = "16G 램 모델입니다. 이번에 32G 모델로 업그레이드하면서 판매하게 되었습니다."
        self.assertFalse(is_matching_macbook(title, desc))

class TestLiveFailureCases(unittest.TestCase):
    """Cases taken from real listings the scraper mishandled."""

    def test_gpu_core_count_is_not_ram(self):
        # "24GPU" / "18GPU" used to parse as 24GB / 18GB of RAM.
        self.assertEqual(parse_ram_from_text("M1 Max 32GB 1TB 24GPU"), [32])
        self.assertEqual(parse_ram_from_text("M3 Pro 12코어 CPU 18GPU 36GB"), [36])

    def test_gpu_core_count_no_longer_blocks_match(self):
        # 1,600,000 KRW M1 Max 32GB, previously dropped as a "false comparison".
        title = "맥북프로 16형 (2021) M1 Max 32GB 1TB 24GPU 스페이스 그레이"
        desc = "작년에 구매했고 새로 M4로 넘어가면서 판매합니다."
        self.assertTrue(is_matching_macbook(title, desc))

    def test_glued_chip_names(self):
        self.assertTrue(is_matching_macbook("맥북프로 16 A2485 M1pro 32G 1T", ""))
        self.assertTrue(is_matching_macbook("맥북프로 M1max 64GB 1TB", ""))

    def test_unitless_ram_storage_shorthand(self):
        # 1,710,000 KRW listing that reported "No valid RAM size found".
        self.assertTrue(is_matching_macbook("맥북프로 16인치 m1 pro 32 512gb", ""))
        self.assertTrue(is_matching_macbook("맥북프로 M2 Max 32/1TB 팝니다", ""))
        self.assertFalse(is_matching_macbook("맥북프로 13인치 2022 m2 /16/1tb", ""))

    def test_max_chip_implies_ram_floor(self):
        # Max-tier chips were never sold under 32GB, so an unstated size is fine.
        self.assertTrue(is_matching_macbook("맥북프로 16인치 M3 Max 팝니다", "깨끗합니다"))
        self.assertTrue(is_matching_macbook("맥북프로 M1 Max 1TB", "풀박스"))
        # A non-Max chip with no stated RAM stays out.
        self.assertFalse(is_matching_macbook("맥북프로 M3 Pro 14인치", "상태 좋아요"))

    def test_storage_keyword_does_not_create_ram(self):
        self.assertEqual(parse_ram_from_text("외장하드 32GB 사은품 증정"), [])
        self.assertEqual(parse_ram_from_text("저장용량 64GB"), [])
        # ...but storage sitting after a different number leaves RAM alone.
        self.assertIn(32, parse_ram_from_text("맥북프로 32GB 512GB SSD"))

    def test_intel_year_only_counts_in_title(self):
        # A purchase date in the description is not an Intel signal.
        title = "맥북프로 14인치 M1 Pro 32GB 512GB"
        desc = "2019년부터 맥만 써왔습니다. 상태 최상."
        self.assertTrue(is_matching_macbook(title, desc))
        # A bare year in the title still names an Intel model.
        self.assertFalse(is_matching_macbook("맥북 프로 16인치 2019 32GB", "M1 충전기 호환"))

    def test_wanted_to_buy_and_parts_listings_excluded(self):
        for bad_title in ["맥북프로 M1 Max 32GB 삽니다", "맥북프로 M2 Max 64GB 구합니다",
                          "맥북프로 M1 Pro 32GB 부품용", "맥북 매입 M3 Max 36GB"]:
            self.assertFalse(is_matching_macbook(bad_title, ""), bad_title)

    def test_price_bound_is_21m(self):
        item = {"title": "맥북프로 M1 Max 32GB 1TB", "description": "", "price": 2100000}
        self.assertTrue(check_macbook_match(item)[0])
        item["price"] = 2100001
        self.assertFalse(check_macbook_match(item)[0])


if __name__ == "__main__":
    unittest.main()
