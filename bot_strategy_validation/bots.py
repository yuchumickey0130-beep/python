"""Claude's eight fixed policies. Policies only receive pre-choice observations."""
from dataclasses import dataclass, field
from decimal import Decimal, localcontext
from fractions import Fraction as F
from typing import Optional


NAMES = {
    'S1': '一徹', 'S2': '直前混雑スイッチ', 'S3': '自己成績窓',
    'S4': '人数移動平均', 'S5': '順位の追い上げ・逃げ切り',
    'S6': '混雑連動の確率型', 'S7': '勝ち残り・負け替え', 'S8': '複合スコア',
}


def decimal_text(value):
    """Finite-decimal game amounts, without binary-float boundary drift."""
    with localcontext() as ctx:
        ctx.prec = 100
        text = format(Decimal(value.numerator) / Decimal(value.denominator), 'f')
    return text.rstrip('0').rstrip('.') if '.' in text else text


def json_safe(value):
    if isinstance(value, F):
        # Preserve arbitrary rational state exactly as well as a readable value.
        return {'numerator': value.numerator, 'denominator': value.denominator,
                'decimal': decimal_text(value)}
    if isinstance(value, dict):
        return {key: json_safe(item) for key, item in value.items()}
    if isinstance(value, (tuple, list)):
        return [json_safe(item) for item in value]
    return value


@dataclass(frozen=True)
class Publication:
    turn: int
    own_wealth: F
    # Only anonymous counts. A bin index i means [5*i, 5*i+5).
    bins: tuple[tuple[int, int], ...]

    def __post_init__(self):
        if sum(count for _, count in self.bins) != 8:
            raise ValueError('A publication must contain exactly eight agents.')

    def as_dict(self):
        return {'turn': self.turn, 'own_wealth': decimal_text(self.own_wealth),
                'bins': [{'lower': i * 5, 'upper': i * 5 + 5, 'count': count}
                         for i, count in self.bins]}


@dataclass(frozen=True)
class Observation:
    turn: int
    wealth: F
    own_choices: tuple[int, ...] = ()
    own_results: tuple[str, ...] = ()
    crowd_counts: tuple[int, ...] = ()
    publication: Optional[Publication] = None
    next_publication_turn: Optional[int] = None

    def __post_init__(self):
        if not 1 <= self.turn <= 16:
            raise ValueError('Turn must be in 1..16.')
        if any(len(values) != self.turn - 1 for values in
               (self.own_choices, self.own_results, self.crowd_counts)):
            raise ValueError('Only completed past turns belong in an observation.')
        if self.publication and self.publication.turn >= self.turn:
            raise ValueError('A publication becomes available on the next turn.')
        if self.next_publication_turn is not None and self.next_publication_turn < self.turn:
            raise ValueError('Next publication cannot be in the past.')

    @property
    def public_age(self):
        return None if self.publication is None else self.turn - 1 - self.publication.turn

    @property
    def previous_crowd(self):
        return self.crowd_counts[-1] if self.crowd_counts else None

    @property
    def investment_results(self):
        return tuple(result for choice, result in zip(self.own_choices, self.own_results) if choice)

    @property
    def consecutive_skips(self):
        count = 0
        for choice in reversed(self.own_choices):
            if choice:
                break
            count += 1
        return count


def provisional_rank(obs):
    """Source's estimated relative position; never a true current rank."""
    publication = obs.publication
    if publication is None:
        return None
    own_bin = int(publication.own_wealth // 5)
    growth = F(11, 10) ** obs.public_age
    above = F(0)
    removed = False
    for index, count in publication.bins:
        if index == own_bin:
            count -= 1
            removed = True
        if count < 0:
            raise ValueError('Own agent is missing from its published bin.')
        lower, upper = F(5 * index) * growth, F(5 * index + 5) * growth
        if obs.wealth >= upper:
            continue
        if obs.wealth < lower:
            above += count
        else:
            above += F(count, 2)
    if not removed:
        raise ValueError('Own published bin is absent.')
    return above / 7


@dataclass(frozen=True)
class Decision:
    probability: F
    reason: str
    details: dict = field(default_factory=dict)

    def __post_init__(self):
        if not F(0) <= self.probability <= F(1):
            raise ValueError('Investment probability must be in [0, 1].')


def deterministic(invest, reason, **details):
    return Decision(F(int(invest)), reason, details)


class Strategy:
    strategy_id = ''

    def state(self):
        return {}

    def update(self, choice, result, crowd):
        pass


class AlwaysInvest(Strategy):
    strategy_id = 'S1'

    def decide(self, obs):
        return deterministic(True, 'always_invest')


class LastCrowd(Strategy):
    strategy_id = 'S2'

    def decide(self, obs):
        if obs.turn == 1:
            return deterministic(True, 'first_turn')
        return deterministic(obs.previous_crowd <= 5, 'previous_crowd',
                             previous_crowd=obs.previous_crowd)


class OwnWindow(Strategy):
    strategy_id = 'S3'

    def decide(self, obs):
        if obs.consecutive_skips >= 2:
            return deterministic(True, 'probe_after_two_skips', skips=obs.consecutive_skips)
        results = obs.investment_results[-3:]
        if not results:
            return deterministic(True, 'no_investment_record')
        rate = F(results.count('Success'), len(results))
        return deterministic(rate >= F(5, 8), 'last_three_investments',
                             results=results, success_rate=rate, skips=obs.consecutive_skips)


class CrowdEMA(Strategy):
    strategy_id = 'S4'

    def __init__(self):
        self.mean = F(4)

    def state(self):
        return {'crowd_ema': self.mean}

    def decide(self, obs):
        return deterministic(self.mean <= F(9, 2), 'crowd_ema', crowd_ema=self.mean)

    def update(self, choice, result, crowd):
        self.mean = F(3, 5) * self.mean + F(2, 5) * crowd


class RankResponse(Strategy):
    strategy_id = 'S5'

    def decide(self, obs):
        if obs.turn == 1:
            return deterministic(True, 'first_turn')
        if obs.publication is None:
            raise ValueError('The first publication must precede turn 2.')
        if obs.public_age >= 3:
            return deterministic(obs.previous_crowd <= 5, 'old_publication_crowd_fallback',
                                 public_age=obs.public_age, previous_crowd=obs.previous_crowd)
        rank = provisional_rank(obs)
        return deterministic(rank >= F(1, 2), 'published_position',
                             provisional_rank=rank, public_age=obs.public_age)


class CrowdProbability(Strategy):
    strategy_id = 'S6'

    def __init__(self):
        self.bias = F(0)

    def state(self):
        return {'probability_bias': self.bias}

    def decide(self, obs):
        if obs.turn == 1:
            base = F(7, 10)
        elif obs.previous_crowd <= 3:
            base = F(9, 10)
        else:
            base = {4: F(4, 5), 5: F(3, 5), 6: F(7, 20),
                    7: F(1, 5), 8: F(1, 10)}[obs.previous_crowd]
        probability = max(F(1, 20), min(F(19, 20), base + self.bias))
        return Decision(probability, 'crowd_probability_with_own_bias',
                        {'base_probability': base, 'bias': self.bias})

    def update(self, choice, result, crowd):
        if choice:
            if result == 'Success':
                self.bias = min(F(1, 5), self.bias + F(1, 20))
            elif result == 'Failure':
                self.bias = max(F(-3, 10), self.bias - F(1, 10))
            else:
                raise ValueError('Investments must have a success or failure result.')


class WinSwitch(Strategy):
    strategy_id = 'S7'

    def decide(self, obs):
        if obs.turn == 1:
            return deterministic(True, 'first_turn')
        if obs.own_choices[-1]:
            return deterministic(obs.own_results[-1] == 'Success', 'previous_investment_result',
                                 previous_result=obs.own_results[-1])
        return deterministic(obs.previous_crowd <= 3, 'crowd_after_noninvestment',
                             previous_crowd=obs.previous_crowd)


class CombinedScore(Strategy):
    strategy_id = 'S8'

    def decide(self, obs):
        if obs.turn == 1:
            return deterministic(True, 'first_turn_early_bonus',
                                 crowd_score=0, own_score=0, rank_score=0, early_score=1, total=1)
        crowd = 1 if obs.previous_crowd <= 4 else (-1 if obs.previous_crowd >= 6 else 0)
        results = obs.investment_results
        own = 0
        rate = F(results.count('Success'), len(results)) if results else None
        if len(results) >= 2:
            own = 1 if rate >= F(7, 10) else (-1 if rate <= F(2, 5) else 0)
        rank_score, rank = 0, None
        if obs.publication is None:
            raise ValueError('The first publication must precede turn 2.')
        if obs.public_age <= 2:
            rank = provisional_rank(obs)
            rank_score = 1 if rank >= F(13, 20) else (-1 if rank <= F(7, 20) else 0)
        early = 1 if obs.turn <= 3 else 0
        total = crowd + own + rank_score + early
        return deterministic(total >= 1, 'combined_score', crowd_score=crowd,
                             own_score=own, rank_score=rank_score, early_score=early,
                             total=total, success_rate=rate, provisional_rank=rank,
                             public_age=obs.public_age)


CLASSES = {cls.strategy_id: cls for cls in (AlwaysInvest, LastCrowd, OwnWindow, CrowdEMA,
                                           RankResponse, CrowdProbability, WinSwitch, CombinedScore)}


def make_strategy(strategy_id):
    return CLASSES[strategy_id]()


def sample_choice(decision, draw=None):
    if decision.probability in (0, 1):
        return int(decision.probability)
    if draw is None or not 0 <= draw < 1:
        raise ValueError('A stochastic choice requires one uniform draw in [0, 1).')
    return int(draw < float(decision.probability))
