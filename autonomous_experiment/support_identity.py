"""Separate research conditions from the participant's order-based guide names."""

REVISION = 'ordered-guides-20270102'
GUIDE_NAMES = ('はじめ', 'まなか', 'しゅう')
CONDITION_NAMES = {'A': '基準支援型', 'B': '限定通知型', 'C': '広範通知型'}


def identity(session, game=None):
    if session.get('study_kind') == 'collection' or not session.get('support_revision'):
        return None
    game = session.get('game', 0) if game is None else game
    if not isinstance(game, int) or not 1 <= game <= 3:
        return None
    names = session.get('support_guide_names', GUIDE_NAMES)
    return {'name': names[game - 1], 'game': game}


def research_identity(session, game=None):
    result = identity(session, game)
    if result is None:
        return {}
    order = session.get('support_intensity_order', [])
    level = order[result['game'] - 1] if len(order) >= result['game'] else session.get('support_intensity')
    return dict(support_guide=result['name'], support_guide_revision=session.get('support_guide_revision', REVISION),
                support_condition_name=CONDITION_NAMES.get(level), support_intensity=level)
