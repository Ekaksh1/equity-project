"""Import checks for the page modules; their logic is tested in test_views, the pages in the browser."""

import unittest


class PageModuleTests(unittest.TestCase):
    def test_today(self):
        from src.pages import today
        self.assertTrue(callable(today.today_page))


if __name__ == "__main__":
    unittest.main()
