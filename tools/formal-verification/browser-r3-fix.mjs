import assert from 'node:assert/strict';
import { createHash, X509Certificate } from 'node:crypto';
import { readFile } from 'node:fs/promises';
import { createRequire } from 'node:module';

const privateDirectory = new URL('../../deploy/.local/r3-fix/', import.meta.url);
const require = createRequire(new URL('browser/package.json', privateDirectory));
const { chromium } = require('playwright-core');
const chrome = process.env.R3_CHROME || 'C:/Program Files/Google/Chrome/Application/chrome.exe';
const tlsFile = new URL('showcase/tls/fullchain.pem', privateDirectory);
const leaf = new X509Certificate(await readFile(tlsFile));
const pin = createHash('sha256').update(leaf.publicKey.export({ type: 'spki', format: 'der' })).digest('base64');
const showcase = 'https://drom-profit.ru:28449';
const mock = 'http://127.0.0.1:28590';
const browser = await chromium.launch({
  executablePath: chrome,
  headless: true,
  args: [
    '--no-proxy-server',
    '--disable-background-networking',
    '--host-resolver-rules=MAP drom-profit.ru 127.0.0.1',
    '--ignore-certificate-errors-spki-list=' + pin,
  ],
});
const comment = 'Синтетический комментарий';
const syntheticNote = { title: 'Синтетика', text: 'Независимая запись' };

async function check(origin, provider) {
  const context = await browser.newContext({
    serviceWorkers: provider === 'MSW' ? 'allow' : 'block',
    viewport: { width: 1440, height: 960 },
  });
  const denied = [];
  await context.route('**/*', (route) => {
    const destination = new URL(route.request().url()).origin;
    if (destination === origin) return route.continue();
    denied.push(destination);
    return route.abort();
  });
  const page = await context.newPage();
  page.setDefaultTimeout(12_000);
  const apiResponse = (method, path) => page.waitForResponse((response) =>
    new URL(response.url()).pathname === path && response.request().method() === method
  );
  const records = page.getByRole('dialog', { name: 'Toyota Camry' });
  const nav = records.getByRole('navigation', { name: 'Разделы записей' });
  const planDialog = page.getByRole('dialog', { name: 'Изменить результат проверки?' });
  const button = (where, name) => where.getByRole('button', { name, exact: true });
  const radio = (name) => records.getByRole('radio', { name, exact: true });
  const selectLegal = () => button(nav, 'Юридическая информация').click();
  const editComment = () => records.getByRole('textbox', { name: 'Комментарий (необязательно)' });
  const capture = [];
  let activeStep = 'import';
  try {
    const session = apiResponse('POST', '/api/session');
    await page.goto(origin);
    await page.getByRole('textbox', { name: 'Ссылка на объявление' }).fill('https://auto.drom.ru/demo/990000001.html');
    const imported = apiResponse('POST', '/api/cars/import');
    await button(page, 'Добавить').click();
    const [sessionResponse, importResponse] = await Promise.all([session, imported]);
    assert.equal(importResponse.status(), 201);
    assert.equal(importResponse.fromServiceWorker(), provider === 'MSW');
    const { token } = await sessionResponse.json();
    const car = await importResponse.json();
    await page.getByRole('link', { name: 'Toyota Camry' }).waitFor();
    await page.locator('img[src*="/demo/vehicles/"]').first().waitFor();
    assert.ok(await page.locator('img[src*="/demo/vehicles/"]').first().evaluate(async (image) => {
      await image.decode();
      return image.naturalWidth > 0;
    }));
    const path = '/api/cars/' + car.id;
    const legal = path + '/legal';
    const request = (method, suffix, revision, body) => page.evaluate(async (input) => {
      const headers = { Authorization: 'Bearer ' + input.token };
      if (input.method !== 'GET') {
        headers['Idempotency-Key'] = crypto.randomUUID();
        headers['X-Car-Revision'] = String(input.revision);
        headers['Content-Type'] = 'application/json';
      }
      const response = await fetch(input.url, {
        method: input.method,
        headers,
        body: JSON.stringify(input.body),
      });
      return { status: response.status, data: await response.json() };
    }, { token, method, url: path + suffix, revision, body });
    const readCar = async () => {
      const result = await request('GET', '');
      assert.equal(result.status, 200);
      return result.data;
    };
    const write = async (method, suffix, body) => {
      const before = await readCar();
      const result = await request(method, suffix, before.revision, body);
      assert.equal(result.status, method === 'POST' ? 201 : 200);
      return result.data;
    };
    const reloadRecords = async () => {
      await page.reload();
      await button(page, 'Все записи').click();
      await records.waitFor();
    };
    const saveLegal = async (expected) => {
      const next = apiResponse('PUT', legal);
      await button(records, 'Сохранить').click();
      const response = await next;
      assert.equal(response.status(), expected);
      return response.json();
    };
    const semanticPlan = (plan, carBefore) => ({
      items: plan.items.map(({ kind, key, title, amount, included }) => ({
        kind,
        key: carBefore.benefits.find((item) => item.id === key)?.source_key ?? key,
        title, amount, included,
      })),
      before_total: plan.before_total,
      after_total: plan.after_total,
    });
    const confirm = async () => {
      const confirmed = apiResponse('PUT', legal);
      await button(planDialog, 'Изменить статус').click();
      assert.equal((await confirmed).status(), 200);
      await planDialog.waitFor({ state: 'hidden' });
      return readCar();
    };

    activeStep = 'legal risk and comment';
    await write('POST', '/notes', syntheticNote);
    await reloadRecords();
    await selectLegal();
    await radio('Обнаружены риски').click();
    await records.getByRole('checkbox', { name: 'Наличие залога' }).check();
    await editComment().fill(comment);
    const found = await saveLegal(200);
    assert.deepEqual(found.legal, { status: 'found', categories: ['pledge'], comment });

    activeStep = 'preview, cancel, then confirm';
    await radio('Не проверено').click();
    const preview = await saveLegal(409);
    await planDialog.getByText('Залог', { exact: true }).waitFor();
    await planDialog.getByText('Комментарий к проверке', { exact: true }).waitFor();
    assert.ok(!(await planDialog.getByText(comment, { exact: true }).count()));
    capture.push(semanticPlan(preview.confirmation, found));
    await button(planDialog, 'Отмена').click();
    await planDialog.waitFor({ state: 'hidden' });
    assert.deepEqual(await readCar(), found);
    if (!(await radio('Не проверено').isChecked())) await radio('Не проверено').click();
    await saveLegal(409);
    const reset = await confirm();
    assert.deepEqual(reset.legal, { status: 'unchecked', categories: [], comment: null });
    assert.deepEqual(reset.notes, found.notes);

    activeStep = 'clear to found loses the comment';
    const clear = await write('PUT', '/legal', { status: 'clear', categories: [], comment });
    await reloadRecords();
    await selectLegal();
    await radio('Обнаружены риски').click();
    await records.getByRole('checkbox', { name: 'Наличие залога' }).check();
    await editComment().fill('');
    const replacement = await saveLegal(409);
    await planDialog.getByText('Комментарий к проверке', { exact: true }).waitFor();
    capture.push(semanticPlan(replacement.confirmation, clear));
    const replaced = await confirm();
    assert.deepEqual(replaced.legal, { status: 'found', categories: ['pledge'], comment: null });
    assert.equal(replaced.benefits.some((item) => item.source_key === 'legal_clear'), false);
    assert.deepEqual(replaced.notes, found.notes);

    activeStep = 'known zero benefit';
    await radio('Риски не обнаружены').click();
    await saveLegal(409);
    const withBenefit = await confirm();
    const benefit = withBenefit.benefits.find((item) => item.source_key === 'legal_clear');
    assert.ok(benefit);
    const zero = await write('PUT', '/benefits/' + benefit.id + '/amount', { amount: 0 });
    await reloadRecords();
    await selectLegal();
    await radio('Не проверено').click();
    const zeroPreview = await saveLegal(409);
    await planDialog.getByText(/0\s*₽/).waitFor();
    capture.push(semanticPlan(zeroPreview.confirmation, zero));
    const afterZero = await confirm();
    assert.equal(afterZero.benefits.some((item) => item.id === benefit.id), false);
    assert.deepEqual(afterZero.notes, found.notes);

    activeStep = 'missing and zero discount';
    await button(nav, 'Цена и торг').click();
    await records.getByText('Скидка продавца —', { exact: true }).waitFor();
    await records.getByRole('textbox', { name: 'Цена после переговоров, ₽' }).fill(String(car.listing.price));
    const savedPrice = apiResponse('PUT', path + '/negotiation');
    await button(records, 'Сохранить').click();
    assert.equal((await savedPrice).status(), 200);
    await records.getByText(/^Скидка продавца 0\s*₽$/).waitFor();
    assert.equal((await readCar()).negotiation.seller_discount, 0);
    assert.deepEqual(denied, []);
    return { provider, photo: true, plans: capture, notesPreserved: true, noExternalRequests: true };
  } catch (error) {
    console.error(provider, activeStep, (await page.getByRole('dialog').allTextContents()).map((value) => value.slice(0, 900)));
    throw error;
  } finally {
    await context.close();
  }
}

try {
  const realResult = await check(showcase, 'Backend');
  const mockResult = await check(mock, 'MSW');
  assert.deepEqual(mockResult.plans, realResult.plans);
  console.log(JSON.stringify({ planParity: true, runs: [realResult, mockResult] }, null, 2));
} finally {
  await browser.close();
}
