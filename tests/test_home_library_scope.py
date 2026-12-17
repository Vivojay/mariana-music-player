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
        for command in ('status', 'home', 'home picks', 'home pick release:abc', 'home status'):
            self.assertFalse(_saved_home_action(command, lambda: 'local:track'))
