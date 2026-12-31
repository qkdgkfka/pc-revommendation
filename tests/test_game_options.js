import test from 'node:test';
import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { GAME_CATEGORIES, GAME_OPTIONS } from '../src/domain/options.js';
import { gameCategoryFor } from '../src/state/initialState.js';

// Windows installs Python as python; python3 there is only a Microsoft Store placeholder.
const PYTHON = process.env.PYTHON || (process.platform === 'win32' ? 'python' : 'python3');

test('offline and live game choices stay identical with at least 200 games and searchable metadata', () => {
  const live = JSON.parse(execFileSync(PYTHON, ['-X', 'utf8', '-c',
    'import json; from pcbuilder.catalogs.game_catalog import GAME_OPTIONS; print(json.dumps(GAME_OPTIONS))'],
    { cwd: new URL('..', import.meta.url), encoding: 'utf8' }));
  assert.ok(GAME_OPTIONS.length >= 200);
  const choices = rows => rows.map(({ id, label, group, category, genre, aliases, english_title, steam_app_id, image_url }) =>
    ({ id, label, group, category, genre, aliases, english_title, steam_app_id: steam_app_id ?? undefined, image_url }));
  assert.deepEqual(choices(GAME_OPTIONS), choices(live));
  assert.equal(new Set(GAME_OPTIONS.map(row => row.id)).size, GAME_OPTIONS.length);
});

test('subculture games are found under their own category, also when only the group is known', () => {
  assert.ok(GAME_CATEGORIES.some(row => row.id === 'subculture' && row.label === '서브컬쳐'));
  for (const id of ['genshin_impact', 'wuthering_waves', 'zenless_zone_zero', 'honkai_star_rail', 'silver_palace', 'neverness_to_everness'])
    assert.equal(gameCategoryFor(id), 'subculture');
  assert.equal(gameCategoryFor('x', [{ id: 'x', group: '서브컬쳐' }]), 'subculture');
  assert.equal(gameCategoryFor('minecraft'), 'game');
});
