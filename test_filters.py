import unittest
from main import is_matching_macbook, parse_ram_size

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

if __name__ == "__main__":
    unittest.main()
