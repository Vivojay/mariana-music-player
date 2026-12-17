"""Recheck the local Home selection when the paired command is dispatched."""
import unittest

from mariana.web_session import _saved_home_action


class HomeScopeTests(unittest.TestCase):
    def test_local_pick_even_with_public_selection(self):
        for card in ('local:track', 'local-summary:favorites'):
            self.assertTrue(_saved_home_action(f'HOME Pick {card} 2', lambda: 'release:public'))

    def test_selection_operations(self):
        for action in ('choices', 'play 3 1', 'versions 3 1', 'queue 3 1', 'cancel'):
            self.assertTrue(_saved_home_action('home ' + action, lambda: 'local:track'))
            self.assertFalse(_saved_home_action('home ' + action, lambda: 'catalogue:public'))

    def test_unrelated_and_public_actions(self):
        self.assertTrue(_saved_home_action('home picks', lambda: None))
        for command in ('status', 'home', 'home pick release:abc', 'home status'):
            self.assertFalse(_saved_home_action(command, lambda: 'local:track'))

    def test_sharing_enables_local_selection_without_enabling_online_discovery(self):
        from mariana.homepage import HomepageService
        from mariana.web_home import browser_homepage

        key = 'local:' + 'a' * 20
        resolved = []

        def target(item):
            resolved.append(item)
            return (key, key) if item == key else None

        home = HomepageService(
            local_loader=lambda: {'items': [{'title': 'Sample', 'kind': 'current', 'card_id': key}]},
            local_target=target,
        )
        self.addCleanup(home.close)
        private = browser_homepage(home, False)
        self.assertFalse(any(s['key'] == 'local' for s in private['sections']))
        self.assertFalse(resolved)
        shared = browser_homepage(home, True)
        self.assertFalse(shared['onlineEnabled'])
        selectable = [item['id'] for s in shared['sections'] for item in s['items'] if item['selectable']]
        self.assertEqual(selectable, [key])
        self.assertIsNone(home.release_target('local:' + 'b' * 20))
        home.close()
        self.assertIsNone(home.release_target(key))
