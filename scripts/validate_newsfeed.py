"""Audit active PDA sources and simulate dispatches before publishing."""
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from cogs.clock import ROLLOVER_QUOTES
from newsfeed import FLAVOR, Newsfeed, clean_message
from newsfeed_events import EVENT_TEMPLATES, LOOT_TEMPLATES, SEMETSKY_TEMPLATES


def main():
    random.seed(42)
    feed = Newsfeed()
    count = 0
    for entry in feed.chatter.get('entries', []):
        clean_message(entry['text'].replace('$whats', 'emissions').replace('$what', 'emission'))
        count += 1
    for conversation in feed.chatter.get('conversations', []):
        for turn in conversation['turns']:
            text = turn['text']
            for token in ('%speaker_name%', '%speaker_first_name%', '%other_first_name%'):
                text = text.replace(token, 'Stalker')
            clean_message(text)
            count += 1
    fields = dict(sector='Cordon', speaker='Rook', fallen='Moth', faction='Duty',
                  rival='Freedom', mutants='boars', anomaly='a Vortex', item='a rifle')
    for templates in (*EVENT_TEMPLATES.values(), *LOOT_TEMPLATES.values(), *SEMETSKY_TEMPLATES.values(), FLAVOR, ROLLOVER_QUOTES):
        for template in templates:
            clean_message(template.format(**fields))
            count += 1
    print(f'Audited {count} active source strings and templates.')
    for category in ('chatter', 'day_rollover', 'fights', 'death_reports', 'obituaries', 'loot_found'):
        for _ in range(300):
            if category == 'chatter':
                messages = [turn.text for turn in feed.dispatch(allow_events=False)]
            elif category == 'day_rollover':
                messages = [random.choice(ROLLOVER_QUOTES)]
            else:
                messages = [feed._event(category).text]
            for message in messages:
                clean_message(message)
        print(f'{category}: 300 dispatches passed')
    print('Zero unresolved placeholders in audited strings and simulated dispatches.')
    for category in SEMETSKY_TEMPLATES:
        for _ in range(100):
            message = feed._event(category, semetsky_chance=1).text
            assert 'Yury Semetsky' in clean_message(message)
        print(f'{category}: 100 Semetsky dispatches passed')


if __name__ == '__main__':
    main()
