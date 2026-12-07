import assert from 'node:assert/strict';
import { createHash, X509Certificate } from 'node:crypto';
import { readFile } from 'node:fs/promises';
import { createRequire } from 'node:module';

const privateRoot = new URL('../deploy/.local/r4/', import.meta.url);
const { chromium } = createRequire(new URL('browser/package.json', privateRoot))('playwright-core');
const cert = new X509Certificate(await readFile(new URL('showcase/tls/fullchain.pem', privateRoot)));
const pin = createHash('sha256').update(cert.publicKey.export({ type: 'spki', format: 'der' })).digest('base64');
const origin = 'https://drom-profit.ru:29449';
const pathEvents = '/api/analytics/events';
const browser = await chromium.launch({
  executablePath: process.env.R4_CHROME || 'C:/Program Files/Google/Chrome/Application/chrome.exe',
  headless: true,
  args: [
    '--no-proxy-server', '--disable-background-networking',
    '--host-resolver-rules=MAP drom-profit.ru 127.0.0.1',
    '--ignore-certificate-errors-spki-list=' + pin,
  ],
});
const denied = [];
const uploads = [];
const contexts = [];
let step = 'startup';

async function openProfile(participant, mode = 'on') {
  const context = await browser.newContext({ serviceWorkers: 'block', viewport: { width: 1440, height: 960 } });
  contexts.push(context);
  await context.route('**/*', (route) => {
    const url = new URL(route.request().url());
    if (url.origin === origin) return route.continue();
    denied.push(url.origin);
    return route.abort();
  });
  const page = await context.newPage();
  page.setDefaultTimeout(13_000);
  page.on('request', (request) => {
    if (new URL(request.url()).pathname === pathEvents) uploads.push(request.postDataJSON());
  });
  const session = responseFor(page, 'POST', '/api/session');
  const list = responseFor(page, 'GET', '/api/cars');
  await page.goto(origin + '/?study=pilot01&participant=' + participant);
  assert.equal((await list).headers()['x-product-analytics'], mode);
  const { token } = await (await session).json();
  await page.getByText('Добавьте первый автомобиль', { exact: true }).waitFor();
  await page.waitForURL(origin + '/');
  return { page, token };
}

function responseFor(page, method, path) {
  return page.waitForResponse((response) =>
    new URL(response.url()).pathname === path && response.request().method() === method
  );
}

const button = (where, name) => where.getByRole('button', { name, exact: true });
const input = (where, name) => where.getByRole('textbox', { name, exact: true });

async function clickAndWait(page, where, label, method, path, status) {
  const expected = responseFor(page, method, path);
  await button(where, label).click();
  const response = await expected;
  assert.equal(response.status(), status, method + ' ' + path);
  return response;
}

function request(page, token, method, path, body, headers = {}) {
  return page.evaluate(async (options) => {
    const response = await fetch(options.path, {
      method: options.method,
      headers: { Authorization: 'Bearer ' + options.token, 'Content-Type': 'application/json',
        'X-Client-Platform': 'web', ...options.headers },
      body: options.body === undefined ? undefined : JSON.stringify(options.body),
    });
    const data = response.status === 204 ? null : await response.json();
    return { status: response.status, data };
  }, { token, method, path, body, headers });
}

async function flush(page) {
  const done = responseFor(page, 'POST', pathEvents);
  await page.evaluate(() => window.dispatchEvent(new PageTransitionEvent('pagehide')));
  assert.equal((await done).status(), 204);
}

try {
  if (process.argv.includes('--off')) {
    const { page } = await openProfile('R03', 'off');
    const before = uploads.length;
    await input(page, 'Ссылка на объявление').fill('bad-closed-fixture');
    await clickAndWait(page, page, 'Добавить', 'POST', '/api/cars/import', 400);
    await page.evaluate(() => window.dispatchEvent(new PageTransitionEvent('pagehide')));
    assert.equal(uploads.length, before);
    assert.deepEqual(denied, []);
    console.log(JSON.stringify({ disabled: true, analyticalRequests: 0, businessStatus: 400 }));
  } else {
    step = 'independent empty session';
    const { page, token } = await openProfile('R01');
    const link = input(page, 'Ссылка на объявление');
    const add = async (value, status) => {
      await link.fill(value);
      return (await clickAndWait(page, page, 'Добавить', 'POST', '/api/cars/import', status)).json();
    };
    step = 'invalid, first and second import';
    assert.equal((await add('synthetic-invalid-link', 400)).code, 'invalid_url');
    await page.getByRole('alert').getByText(/корректную ссылку/).waitFor();
    const first = await add('https://auto.drom.ru/demo/990000001.html', 201);
    await add('https://auto.drom.ru/demo/990000002.html', 201);
    await page.getByRole('link', { name: 'Mazda 6' }).waitFor();
    const base = '/api/cars/' + first.id;
    const legal = base + '/legal';
    const records = page.getByRole('dialog', { name: 'Toyota Camry' });
    const nav = records.getByRole('navigation', { name: 'Разделы записей' });
    const confirmation = page.getByRole('dialog', { name: 'Изменить результат проверки?' });
    const move = (section) => button(nav, section).click();
    const radio = (label) => records.getByRole('radio', { name: label, exact: true });
    const save = (suffix, status = 200, label = 'Сохранить', method = 'PUT') =>
      clickAndWait(page, records, label, method, base + suffix, status);

    step = 'description and legal';
    await button(page, 'Читать описание').first().click();
    await page.keyboard.press('Escape');
    await button(page, 'Добавить информацию').first().click();
    await move('Юридическая информация');
    await radio('Обнаружены риски').click();
    await records.getByRole('checkbox', { name: 'Наличие залога' }).check();
    await input(records, 'Комментарий (необязательно)').fill('Синтетический комментарий');
    await save('/legal');

    step = 'technical, expense, benefit, note and negotiation';
    await move('Тех. состояние');
    await button(records, 'Добавить недостаток').click();
    await input(records, 'Название недостатка').fill('Синтетический недостаток');
    await save('/defects', 201, 'Сохранить', 'POST');
    await move('Расходы');
    await button(records, 'Добавить расход').click();
    await input(records, 'Название расхода').fill('Синтетический расход');
    await input(records, 'Предполагаемая стоимость, ₽ (необязательно)').fill('700');
    await save('/expenses', 201, 'Сохранить расход', 'POST');
    await move('Преимущества');
    await button(records, 'Добавить преимущество').click();
    await input(records, 'Название преимущества').fill('Синтетическое преимущество');
    await input(records, 'Персональная ценность, ₽ (необязательно)').fill('300');
    await save('/benefits', 201, 'Сохранить преимущество', 'POST');
    await move('Текстовые заметки');
    await button(records, 'Добавить заметку').click();
    await input(records, 'Заголовок (необязательно)').fill('Синтетика');
    await input(records, 'Текст заметки').fill('Несвязанная синтетическая заметка');
    const note = await save('/notes', 201, 'Сохранить заметку', 'POST');
    await move('Цена и торг');
    await input(records, 'Цена после переговоров, ₽').fill(String(first.listing.price - 1000));
    await save('/negotiation');
    await move('Все записи');
    await page.keyboard.press('Escape');
    await button(page, 'Итоговая стоимость').click();

    step = 'replay, preview and cancel, conflict and confirm';
    const original = await note.request().allHeaders();
    const replay = await request(page, token, 'POST', base + '/notes', note.request().postDataJSON(), {
      'Idempotency-Key': original['idempotency-key'], 'X-Car-Revision': original['x-car-revision'],
    });
    assert.equal(replay.status, 201);
    assert.deepEqual(replay.data, await note.json());
    const before = (await request(page, token, 'GET', base)).data;
    const conflict = await request(page, token, 'PUT', legal,
      { status: 'unchecked', categories: [] }, { 'Idempotency-Key': crypto.randomUUID(), 'X-Car-Revision': '1' });
    assert.equal(conflict.data.code, 'revision_conflict');
    await button(page, 'Все записи').first().click();
    await move('Юридическая информация');
    await radio('Не проверено').click();
    assert.equal((await (await save('/legal', 409)).json()).code, 'confirmation_required');
    await confirmation.getByText('Комментарий к проверке', { exact: true }).waitFor();
    await button(confirmation, 'Отмена').click();
    assert.deepEqual((await request(page, token, 'GET', base)).data, before);
    if (!(await radio('Не проверено').isChecked())) await radio('Не проверено').click();
    await save('/legal', 409);
    await clickAndWait(page, confirmation, 'Изменить статус', 'PUT', legal, 200);
    await confirmation.waitFor({ state: 'hidden' });
    assert.deepEqual((await request(page, token, 'GET', base)).data.notes, before.notes);

    step = 'flush, reload and isolation';
    await flush(page);
    const sent = uploads.at(-1);
    assert.equal((await request(page, token, 'POST', pathEvents, sent)).status, 204);
    const reload = responseFor(page, 'GET', '/api/cars');
    await page.goto(origin + '/?study=pilot99&participant=R99');
    assert.equal((await (await reload).json()).length, 2);
    await page.waitForURL(origin + '/');
    await flush(page);
    const next = await openProfile('R02');
    assert.notEqual(next.token, token);
    await flush(next.page);
    for (const batch of uploads) {
      assert.ok(batch.events.length <= 20);
      for (const event of batch.events) {
        assert.ok(Object.keys(event).every((key) => ['event', 'id', 'occurred_at', 'study', 'participant', 'feature'].includes(key)));
      }
    }
    assert.deepEqual(denied, []);
    console.log(JSON.stringify({
      participants: 2, validImports: 2, invalidImports: 1, saves: 7, replayAndBatchRetry: true,
      cancelAndRevisionConflict: true, studyReloadAndEmptyProfile: true, localOnly: true,
      analyticalRequests: uploads.length, clientEventsSentIncludingReplay: uploads.reduce((n, batch) => n + batch.events.length, 0),
    }));
  }
} catch (error) {
  const page = contexts[0]?.pages()[0];
  console.error(step, await page?.getByRole('dialog').allTextContents());
  throw error;
} finally {
  await browser.close();
}
