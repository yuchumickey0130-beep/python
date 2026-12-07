"""Synchronous, offline eight-bot experiment with separate observation/answer logs."""
import csv
from dataclasses import dataclass, field
from fractions import Fraction as F
import hashlib
import json
from pathlib import Path
import platform
import random
from datetime import datetime, timezone

from bots import (CLASSES, NAMES, Observation, Publication, decimal_text, json_safe,
                  make_strategy, sample_choice)

VERSION = 'claude-first-eight-v1'
SOURCE_HASH = '62100ae1a97f51fc96871a324656fdbae52ed4d4eb04f28b335470b3047a7be7'
ROOT = Path(__file__).resolve().parent


def encoded(value):
    return json.dumps(json_safe(value), ensure_ascii=False, sort_keys=True, separators=(',', ':'))


def derived_seed(seed, replicate, *parts):
    raw = json.dumps([seed, replicate, *parts], ensure_ascii=True, separators=(',', ':')).encode()
    return int.from_bytes(hashlib.sha256(raw).digest(), 'big')


def publication_schedule(seed, replicate, game, bot_id):
    gaps = [2, 3, 4, 5]
    random.Random(derived_seed(seed, replicate, 'publication', game, bot_id)).shuffle(gaps)
    schedule = [1]
    for gap in gaps:
        schedule.append(schedule[-1] + gap)
    return tuple(schedule)


def histogram(wealths):
    counts = {}
    for wealth in wealths:
        index = int(wealth // 5)
        counts[index] = counts.get(index, 0) + 1
    return tuple(sorted(counts.items()))


def settle(wealths, choices, rng):
    investors = [i for i, choice in enumerate(choices) if choice]
    winners = set(investors if len(investors) <= 4 else rng.sample(investors, 4))
    results, after = [], []
    for i, (wealth, choice) in enumerate(zip(wealths, choices)):
        if not choice:
            result, multiplier = 'NotInvested', F(11, 10)
        elif i in winners:
            result, multiplier = 'Success', F(29, 25)
        else:
            result, multiplier = 'Failure', F(1)
        results.append(result)
        after.append(wealth * multiplier)
    return tuple(after), tuple(results), tuple(sorted(winners))


@dataclass
class Actor:
    bot_id: str
    strategy: object
    wealth: F = F(500)
    own_choices: list = field(default_factory=list)
    own_results: list = field(default_factory=list)
    publication: object = None

    def observe(self, turn, crowd_history, schedule):
        upcoming = next((t for t in schedule if t >= turn), None)
        return Observation(turn, self.wealth, tuple(self.own_choices), tuple(self.own_results),
                           tuple(crowd_history), self.publication, upcoming)


OBSERVATION_FIELDS = [
    'run_id', 'game', 'turn', 'bot_id', 'wealth_before', 'previous_choice', 'previous_result',
    'previous_num_invested', 'past_choices_json', 'past_results_json', 'past_crowd_counts_json',
    'last_public_turn', 'public_age', 'time_to_public', 'published_own_wealth',
    'histogram_before_json', 'choice', 'result', 'wealth_after', 'num_invested',
    'num_success', 'num_failed', 'num_not_invested', 'public_updated_after_turn',
]
TRUTH_FIELDS = [
    'run_id', 'game', 'turn', 'bot_id', 'strategy_id', 'strategy_name',
    'true_investment_probability', 'probability_numerator', 'probability_denominator',
    'choice_uniform_draw', 'decision_reason', 'decision_details_json',
    'internal_state_before_json', 'internal_state_after_json', 'true_current_rank_before',
]
SUMMARY_FIELDS = [
    'run_id', 'game', 'bot_id', 'strategy_id', 'strategy_name', 'investment_count',
    'success_count', 'failure_count', 'noninvestment_count', 'final_wealth', 'final_rank',
]


def simulate_run(seed=20261207, replicate=1):
    """One independent world: the same anonymous identities play three reset games."""
    run_id = f'R{replicate:06d}'
    strategy_ids = list(CLASSES)
    random.Random(derived_seed(seed, replicate, 'identity')).shuffle(strategy_ids)
    mapping = {f'B{i+1:02d}': sid for i, sid in enumerate(strategy_ids)}
    observations, truth, summaries, rounds, schedules = [], [], [], [], {}
    for game in range(1, 4):
        # New objects reset every policy's memory. Identity and rule remain fixed.
        actors = [Actor(bot_id, make_strategy(sid)) for bot_id, sid in mapping.items()]
        schedule = {a.bot_id: publication_schedule(seed, replicate, game, a.bot_id) for a in actors}
        schedules[str(game)] = {bid: list(turns) for bid, turns in schedule.items()}
        crowd_history = []
        for turn in range(1, 17):
            before = tuple(a.wealth for a in actors)
            views = [a.observe(turn, crowd_history, schedule[a.bot_id]) for a in actors]
            states_before = [encoded(a.strategy.state()) for a in actors]
            # Every plan is computed from the same completed history, before any result/update.
            plans = [a.strategy.decide(view) for a, view in zip(actors, views)]
            draws = [random.Random(derived_seed(seed, replicate, 'choice', game, a.bot_id, turn)).random()
                     if plan.probability not in (0, 1) else None for a, plan in zip(actors, plans)]
            choices = [sample_choice(plan, draw) for plan, draw in zip(plans, draws)]
            after, results, winners = settle(before, choices,
                random.Random(derived_seed(seed, replicate, 'lottery', game, turn)))
            total = sum(choices)
            for i, (actor, view, plan) in enumerate(zip(actors, views, plans)):
                publication = view.publication
                observations.append(dict(
                    run_id=run_id, game=game, turn=turn, bot_id=actor.bot_id,
                    wealth_before=decimal_text(before[i]),
                    previous_choice=view.own_choices[-1] if view.own_choices else None,
                    previous_result=view.own_results[-1] if view.own_results else None,
                    previous_num_invested=view.previous_crowd,
                    past_choices_json=encoded(view.own_choices), past_results_json=encoded(view.own_results),
                    past_crowd_counts_json=encoded(view.crowd_counts),
                    last_public_turn=publication.turn if publication else None,
                    public_age=view.public_age,
                    time_to_public=view.next_publication_turn - turn if view.next_publication_turn else None,
                    published_own_wealth=decimal_text(publication.own_wealth) if publication else None,
                    histogram_before_json=encoded(publication.as_dict()['bins']) if publication else '',
                    choice=choices[i], result=results[i], wealth_after=decimal_text(after[i]),
                    num_invested=total, num_success=len(winners), num_failed=total-len(winners),
                    num_not_invested=8-total,
                    public_updated_after_turn=int(turn in schedule[actor.bot_id]),
                ))
                actor.strategy.update(choices[i], results[i], total)
                truth.append(dict(
                    run_id=run_id, game=game, turn=turn, bot_id=actor.bot_id,
                    strategy_id=actor.strategy.strategy_id, strategy_name=NAMES[actor.strategy.strategy_id],
                    true_investment_probability=decimal_text(plan.probability),
                    probability_numerator=plan.probability.numerator,
                    probability_denominator=plan.probability.denominator,
                    choice_uniform_draw=repr(draws[i]) if draws[i] is not None else '',
                    decision_reason=plan.reason, decision_details_json=encoded(plan.details),
                    internal_state_before_json=states_before[i],
                    internal_state_after_json=encoded(actor.strategy.state()),
                    true_current_rank_before=1+sum(w > before[i] for w in before),
                ))
                actor.wealth = after[i]
                actor.own_choices.append(choices[i])
                actor.own_results.append(results[i])
            crowd_history.append(total)
            new_bins = histogram(after)
            updated = []
            for actor in actors:
                if turn in schedule[actor.bot_id]:
                    actor.publication = Publication(turn, actor.wealth, new_bins)
                    updated.append(actor.bot_id)
            rounds.append(dict(run_id=run_id, game=game, turn=turn,
                               bot_order=[a.bot_id for a in actors],
                               wealth_before=[decimal_text(w) for w in before], choices=choices,
                               successful_bot_ids=[actors[i].bot_id for i in winners],
                               results=list(results), wealth_after=[decimal_text(w) for w in after],
                               public_updated_bot_ids=updated))
        for actor in actors:
            summaries.append(dict(run_id=run_id, game=game, bot_id=actor.bot_id,
                strategy_id=actor.strategy.strategy_id, strategy_name=NAMES[actor.strategy.strategy_id],
                investment_count=sum(actor.own_choices), success_count=actor.own_results.count('Success'),
                failure_count=actor.own_results.count('Failure'),
                noninvestment_count=actor.own_results.count('NotInvested'),
                final_wealth=decimal_text(actor.wealth),
                final_rank=1+sum(other.wealth > actor.wealth for other in actors)))
    return dict(observations=observations, truth=truth, summaries=summaries, rounds=rounds,
                assignment=mapping, schedules=schedules, run_id=run_id)


def write_experiment(output, seed=20261207, replicates=1):
    if replicates < 1:
        raise ValueError('反復数は1以上にしてください。')
    source = ROOT/'source'/'claude_first_response.md'
    actual_hash = hashlib.sha256(source.read_bytes()).hexdigest()
    if actual_hash != SOURCE_HASH:
        raise ValueError('保存された原文のハッシュが固定版と異なります。版を確認してください。')
    output = Path(output).resolve()
    output.mkdir(parents=True, exist_ok=False)  # Never overwrite an existing experiment.
    answers = output/'answer_key'
    answers.mkdir()
    rows, assignments, schedules = 0, {}, {}
    with (output/'observations.csv').open('w', encoding='utf-8-sig', newline='') as obs_file, \
         (answers/'turn_truth.csv').open('w', encoding='utf-8-sig', newline='') as truth_file, \
         (answers/'game_summary.csv').open('w', encoding='utf-8-sig', newline='') as summary_file, \
         (answers/'rounds.jsonl').open('w', encoding='utf-8') as round_file:
        obs_writer = csv.DictWriter(obs_file, OBSERVATION_FIELDS)
        truth_writer = csv.DictWriter(truth_file, TRUTH_FIELDS)
        summary_writer = csv.DictWriter(summary_file, SUMMARY_FIELDS)
        for writer in (obs_writer, truth_writer, summary_writer):
            writer.writeheader()
        for replicate in range(1, replicates+1):
            run = simulate_run(seed, replicate)
            obs_writer.writerows(run['observations'])
            truth_writer.writerows(run['truth'])
            summary_writer.writerows(run['summaries'])
            for record in run['rounds']:
                round_file.write(encoded(record)+'\n')
            rows += len(run['observations'])
            assignments[run['run_id']] = run['assignment']
            schedules[run['run_id']] = run['schedules']
    (answers/'assignment_and_schedules.json').write_text(
        json.dumps({'assignments': assignments, 'schedules': schedules}, ensure_ascii=False, indent=2),
        encoding='utf-8')
    generated = ['observations.csv', 'answer_key/turn_truth.csv', 'answer_key/game_summary.csv',
                 'answer_key/rounds.jsonl', 'answer_key/assignment_and_schedules.json']
    manifest = dict(status='complete', version=VERSION, seed=seed, replicates=replicates,
        games=3, turns_per_game=16, bots=8, observation_rows=rows,
        created_at_utc=datetime.now(timezone.utc).isoformat(), python_version=platform.python_version(),
        source_sha256=actual_hash,
        implementation_sha256={name: hashlib.sha256((ROOT/name).read_bytes()).hexdigest()
                               for name in ('bots.py', 'simulation.py', 'run.py')},
        generated_sha256={name: hashlib.sha256((output/name).read_bytes()).hexdigest() for name in generated},
        random_streams='SHA256 of [seed,replicate,stream,game,bot,turn]; Python random.Random',
        histogram='zero-origin, width 5, left-inclusive/right-exclusive; sparse counts include all 8',
        numeric_calculation='exact rational arithmetic for wealth, policy state and thresholds',
        join_keys=['run_id', 'game', 'turn', 'bot_id'],
        analysis_input='observations.csv: pre-choice inputs and target/post-result columns are separated by name',
        warning='Do not train on answer_key, same-turn outcomes, or other bots current private wealth.')
    (output/'manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding='utf-8')
    return manifest
