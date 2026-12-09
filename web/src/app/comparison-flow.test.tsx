import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import type { ByRoleOptions } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { http, HttpResponse } from 'msw';
import { setupServer } from 'msw/node';
import { afterAll, afterEach, beforeAll, beforeEach, expect, it, vi } from 'vitest';
import { badges } from '../../../shared/fixtures/refinement-vectors.json';
import { demoCars } from '@/mocks/demo';
import { mvpHandlers } from '@/mocks/mvp-handlers';
import { App } from './App';
import { ComparisonTable } from '@/widgets/comparison-table/ComparisonTable';

const config = { mode: 'mock', scenario: 'empty', baseUrl: 'https://api.example.test' } as const;
const server = setupServer(...mvpHandlers(config, localStorage, undefined, 0));
const root = document.documentElement;

beforeAll(() => server.listen({ onUnhandledRequest: 'error' }));
beforeEach(() => {
  localStorage.clear();
  history.replaceState(null, '', '/');
});
afterEach(() => server.resetHandlers());
afterAll(() => server.close());

// Build the DOM error once if the wait expires, while keeping role and name matching.
function waitForRole(role: string, options?: ByRoleOptions, container = document.body) {
  const scope = within(container);
  return waitFor(() => {
    const element = scope.queryByRole(role, options);
    if (!element) throw new Error(`Waiting for role "${role}" with name "${options?.name ?? ''}"`);
    return element;
  }, { container });
}

async function add(id: number) {
  const field = screen.getByRole('textbox', { name: 'Ссылка на объявление' });
  const form = within(field.closest('form')!);
  fireEvent.change(field, { target: { value: `https://auto.drom.ru/demo/${id}.html` } });
  await userEvent.click(form.getByRole('button', { name: 'Добавить' }));
}

function overviewGroup(editor: ReturnType<typeof within>, name: RegExp) {
  return within(editor.getByRole('heading', { level: 3, name }).closest('section')!);
}

function comparisonRow(table: ReturnType<typeof within>, label: string) {
  const title = table.getByText(label, { selector: 'th[scope="row"], th[scope="row"] > button' });
  const row = title.closest('tr')!;
  within(row).getByRole('rowheader', { name: label });
  return row;
}

function comparisonDisclosure(table: ReturnType<typeof within>, label: string) {
  const header = within(comparisonRow(table, label)).getByRole('rowheader', { name: label });
  return within(header).getByRole('button', { name: label });
}

it('starts empty, imports two cars, preserves independent disclosures and namespaces all SVGs', async () => {
  render(<App config={config} />);
  expect(await screen.findByText('Добавьте первый автомобиль')).toBeVisible();
  const field = screen.getByRole('textbox', { name: 'Ссылка на объявление' });
  const intro = screen.getByText(/^Добавляйте автомобили по ссылке/);
  expect(screen.queryByRole('table')).not.toBeInTheDocument();
  expect(screen.getByRole('button', { name: 'Добавить' })).toBeDisabled();
  await add(990000001);
  expect(await waitForRole('link', { name: 'Toyota Camry' })).toBeVisible();
  const comparison = screen.getByRole('region', { name: 'Таблица сравнения' });
  const viewport = comparison.parentElement!;
  const header = within(comparison.querySelector('thead')!);
  const fill = () => viewport.style.getPropertyValue('--car-fill');
  expect(fill()).toBe('0.5');
  expect(header.getAllByRole('columnheader')).toHaveLength(2);
  expect(intro).not.toBeInTheDocument();
  expect(screen.getByRole('textbox', { name: 'Ссылка на объявление' })).toBe(field);
  await waitFor(() => expect(field).toHaveFocus());
  await add(990000002);
  const secondLink = await waitForRole('link', { name: 'Mazda 6' }, comparison);
  expect(secondLink).toBeVisible();
  expect(secondLink.closest('th')).not.toHaveTextContent(/₽|Рыночная оценка/);
  expect(fill()).toBe('1');
  expect(viewport.style.getPropertyValue('--car-count')).toBe('2');
  expect(screen.getByRole('textbox', { name: 'Ссылка на объявление' })).toBe(field);
  expect(field).toHaveValue('');
  const table = within(within(comparison).getByRole('table', { name: 'Сравнение автомобилей' }));
  const notes = comparisonDisclosure(table, 'Заметки');
  const economy = comparisonDisclosure(table, 'Итоговая стоимость');
  const features = comparisonDisclosure(table, 'Дополнительные характеристики');
  for (const control of [notes, economy, features]) {
    control.focus();
    await userEvent.keyboard('[Space]');
    expect(control).toHaveAttribute('aria-expanded', 'true');
  }
  expect(comparisonRow(table, 'Цена объявления')).toHaveTextContent(/2\s300\s000 ₽.*1\s450\s000 ₽/);
  expect(comparisonRow(table, 'Рыночная оценка Дрома')).toHaveTextContent(
    /Нет данных.*1\s460\s000 ₽/,
  );
  expect(screen.getAllByText('Нет заметок')).toHaveLength(2);
  await userEvent.click(notes);
  expect(notes).toHaveAttribute('aria-expanded', 'false');
  expect(economy).toHaveAttribute('aria-expanded', 'true');
  expect(features).toHaveAttribute('aria-expanded', 'true');

  const diagrams = Array.from(root.querySelectorAll('svg')).filter((svg) =>
    svg.querySelector('[data-part-id]'),
  );
  expect(diagrams).toHaveLength(2);
  const ids = diagrams.flatMap((svg) =>
    Array.from(svg.querySelectorAll('[id]'), (value) => value.id),
  );
  expect(new Set(ids).size).toBe(ids.length);
  for (const svg of diagrams) {
    expect(svg.querySelectorAll('[data-part-id]')).toHaveLength(13);
    const localIds = new Set(Array.from(svg.querySelectorAll('[id]'), (value) => value.id));
    for (const node of svg.querySelectorAll('*')) {
      for (const attr of Array.from(node.attributes)) {
        const match = /url\(#([^)]*)\)/.exec(attr.value);
        if (match) expect(localIds.has(match[1]!)).toBe(true);
        if (attr.localName === 'href' && attr.value.startsWith('#'))
          expect(localIds.has(attr.value.slice(1))).toBe(true);
      }
    }
  }

  await add(990000001);
  expect(await waitForRole('alert')).toHaveTextContent('Этот автомобиль уже добавлен');
  expect(header.getAllByRole('columnheader')).toHaveLength(3);
});

it('switches the visual header when the photo boundary crosses the viewport', async () => {
  let notify!: IntersectionObserverCallback;
  const observe = vi.fn();
  const disconnect = vi.fn();
  const observer = { observe, disconnect } as unknown as IntersectionObserver;
  vi.stubGlobal(
    'IntersectionObserver',
    class {
      constructor(callback: IntersectionObserverCallback) {
        notify = callback;
        return observer;
      }
    },
  );

  try {
    const app = render(<App config={config} />);
    await screen.findByText('Добавьте первый автомобиль');
    await add(990000001);

    const region = await waitForRole('region', { name: 'Таблица сравнения' });
    const viewport = region.parentElement!;
    const compactHeader = region.previousElementSibling!;
    const fullLink = screen.getByRole('link', { name: 'Toyota Camry' });
    const fullHeader = fullLink.closest('th')!;
    const changePhotoPosition = (bottom: number) =>
      act(() =>
        notify([{ boundingClientRect: { bottom } } as IntersectionObserverEntry], observer),
      );

    expect(observe).toHaveBeenCalledWith(compactHeader.previousElementSibling);
    expect(viewport).toHaveAttribute('data-compact', 'false');
    expect(compactHeader).toHaveAttribute('inert');
    expect(fullHeader).not.toHaveTextContent(/₽|Рыночная оценка/);
    const card = within(fullHeader);
    const demoPhoto = card.getByTitle('Демонстрационное фото модели');
    expect(demoPhoto).toHaveAttribute('src', '/demo/vehicles/camry-xv50-silver.jpg');
    fireEvent.error(demoPhoto);
    expect(card.getByRole('img', { name: 'Нет фотографии' })).toBeVisible();
    expect(card.getByRole('button', { name: 'Удалить Toyota Camry' })).toBeVisible();
    expect(card.getByRole('button', { name: '2018' })).toBeVisible();
    expect(card.getByRole('button', { name: 'Владивосток' })).toBeVisible();

    changePhotoPosition(-1);
    expect(viewport).toHaveAttribute('data-compact', 'true');
    expect(compactHeader).toHaveAttribute('aria-hidden', 'false');
    expect(compactHeader).not.toHaveAttribute('inert');
    expect(compactHeader).toHaveTextContent(/^Toyota Camry$/);
    expect(compactHeader.querySelector('img, [data-photo-placeholder], button')).toBeNull();
    const compactLink = within(compactHeader as HTMLElement).getByRole('link', {
      name: 'Toyota Camry',
    });
    expect(compactLink).toHaveAttribute('href', fullLink.getAttribute('href'));
    expect(compactLink).toHaveAttribute('target', '_blank');
    expect(compactLink).toHaveAttribute('rel', 'noopener noreferrer');

    changePhotoPosition(1);
    expect(viewport).toHaveAttribute('data-compact', 'false');
    expect(compactHeader).toHaveAttribute('inert');
    expect(screen.getByRole('link', { name: 'Toyota Camry' }).closest('th')).toBe(fullHeader);
    app.unmount();
    expect(disconnect).toHaveBeenCalledOnce();
  } finally {
    vi.unstubAllGlobals();
  }
});

function renderDemo() {
  const demo = { ...config, scenario: 'seeded' } as const;
  server.use(...mvpHandlers(demo, localStorage, undefined, 0));
  render(<App config={demo} />);
}

async function openDemoRecords(name = 'Toyota Camry') {
  renderDemo();
  const index = name === 'Mazda 6' ? 1 : 0;
  const opener = await waitFor(() => {
    const button = screen.queryAllByText('Все записи', { selector: 'button' })[index];
    if (!button) throw new Error(`Waiting for the records opener for ${name}`);
    return button;
  });
  fireEvent.click(opener);
  return waitForRole('dialog', { name });
}

it('saves the negotiated purchase price and updates the total through MSW', async () => {
  const widget = await openDemoRecords();
  const editor = within(widget);
  const table = within(screen.getByRole('table', { name: 'Сравнение автомобилей' }));
  await userEvent.click(
    within(editor.getByRole('navigation', { name: 'Разделы записей' })).getByRole('button', {
      name: 'Цена и торг',
    }),
  );
  const input = editor.getByRole('textbox', { name: 'Цена после переговоров, ₽' });
  const save = editor.getByRole('button', { name: 'Сохранить' });
  expect(save).toBeDisabled();
  expect(editor.getByRole('button', { name: 'Отмена' })).toBeDisabled();
  fireEvent.change(input, { target: { value: '2280000' } });
  expect(editor.getByText(/Скидка продавца 20\s000 ₽ \(по черновику\)/)).toBeVisible();
  expect(editor.getByText('По сохранённой цене')).toBeVisible();
  expect(save).toBeEnabled();
  expect(editor.getByRole('button', { name: 'Отмена' })).toBeEnabled();
  expect(table.getByText(/2\s237\s000/)).toBeVisible();
  await userEvent.click(save);
  expect(await table.findByText(/2\s267\s000/)).toBeVisible();
});

it.each([
  { expanded: false, key: '{Enter}' },
  { expanded: true, key: '[Space]' },
])(
  'opens the selected car from its total without changing disclosure ($key)',
  async ({ expanded, key }) => {
    renderDemo();
    const table = within(await waitForRole('table', { name: 'Сравнение автомобилей' }));
    const disclosure = comparisonDisclosure(table, 'Итоговая стоимость');
    if (expanded) fireEvent.click(disclosure);
    const total = within(comparisonRow(table, 'Итоговая стоимость')).getByRole('button', {
      name: /^Итоговая стоимость · Mazda 6 ·/,
    });
    total.focus();
    await userEvent.keyboard(key);
    const dialog = within(await waitForRole('dialog', { name: 'Mazda 6' }));
    expect(dialog.getByRole('heading', { name: 'Цена и торг' })).toBeVisible();
    expect(dialog.getByRole('textbox', { name: 'Цена после переговоров, ₽' })).toHaveFocus();
    await userEvent.click(dialog.getByRole('button', { name: 'Закрыть диалог' }));
    expect(disclosure).toHaveAttribute('aria-expanded', String(expanded));
    expect(!!table.queryByRole('rowheader', { name: /^Ориентир для торга/ })).toBe(expanded);
  },
);

it.each([
  [/Mazda 6 · 890\s000/, '10 000 ₽ ниже ориентира для торга', 'below', false],
  [/Toyota Camry · 1\s000\s000/, '100 000 ₽ выше ориентира для торга', 'above', false],
  [/Toyota RAV4 · 1\s000\s000/, '100 000 ₽ выше ориентира для торга', 'above', true],
  [/Mazda 6 · 900\s000/, 'Совпадает с ориентиром для торга', 'neutral', false],
  [/Toyota Camry · 220\s000/, 'Нет положительного ориентира для торга', 'neutral', false],
] as const)('shows the offer status for %s', async (name, message, direction, provisional) => {
  const demo = { ...config, scenario: 'economy' } as const;
  server.use(...mvpHandlers(demo, localStorage, undefined, 0));
  render(<App config={demo} />);
  const table = within(await waitForRole('table', { name: 'Сравнение автомобилей' }));
  fireEvent.click(table.getByRole('button', { name }));
  const dialog = within(await waitForRole('dialog'));
  expect(
    dialog.getByRole('heading', {
      name: provisional ? 'Предварительная оценка предложения' : 'Оценка предложения',
    }),
  ).toBeVisible();
  expect(dialog.getByText(message)).toHaveAttribute('data-direction', direction);
  if (message === 'Нет положительного ориентира для торга')
    expect(dialog.getByText('Ориентир для торга').parentElement).toHaveTextContent('—');
});

it('keeps the disclosure state and updates the expense summary and comparison total after a save', async () => {
  const widget = await openDemoRecords();
  const editor = within(widget);
  const table = within(screen.getByRole('table', { name: 'Сравнение автомобилей' }));
  const groupButton = (name: string | RegExp) =>
    within(editor.getByRole('heading', { level: 3, name })).getByRole('button');
  fireEvent.click(groupButton('Уточнения 4 записи'));
  const expenseGroup = groupButton(/^Расходы 4 записи 37\s000 ₽$/);
  const expensePanel = within(
    document.getElementById(expenseGroup.getAttribute('aria-controls')!)!,
  );
  fireEvent.click(expensePanel.getByRole('button', { name: 'Износ сайлентблоков' }));
  const estimate = editor.getByLabelText(/Предполагаемая стоимость/);
  expect(estimate).toHaveValue('12000');
  fireEvent.change(estimate, { target: { value: '15000' } });
  fireEvent.click(editor.getByText('Сохранить расход', { selector: 'button' }));
  expect(await table.findByText(/2\s240\s000/)).toBeVisible();
  expect(editor.getByText(/^40\s000 ₽$/)).toBeVisible();
  const navigation = within(editor.getByRole('navigation', { name: 'Разделы записей' }));
  fireEvent.click(navigation.getByRole('button', { name: 'Все записи' }));
  expect(groupButton(/^Расходы 4 записи 40\s000 ₽$/)).toBeVisible();
  expect(groupButton('Уточнения 4 записи')).toHaveAttribute('aria-expanded', 'false');
});

it('keeps sources reachable without adding links to compact expense cards', async () => {
  const editor = within(await openDemoRecords());
  fireEvent.click(editor.getByRole('button', { name: 'Расходы' }));
  expect(editor.queryByRole('button', { name: /^Источник/ })).toBeNull();
  fireEvent.click(editor.getByRole('button', { name: /Редактировать: Износ сайлентблоков/ }));
  fireEvent.click(editor.getByRole('button', { name: 'Источник · Техническое состояние' }));
  expect(editor.getByRole('heading', { name: 'Техническое состояние' })).toBeVisible();
});

it('opens saved categories in navigation order and operates the disclosures from the keyboard', async () => {
  const widget = await openDemoRecords();
  const editor = within(widget);
  const groups = editor.getAllByRole('button', { expanded: true });
  expect(groups.map((group) => group.textContent?.replace(/\s+/g, ' ').trim())).toEqual([
    'Уточнения 4 записи',
    'Цена и торг',
    'Расходы 4 записи 37 000 ₽',
    'Преимущества 4 преимущества 50 000 ₽',
    'Состояние кузова Проверено 6 из 13 деталей',
    'Тех. состояние 2 недостатка',
    'ДТП 2 происшествия',
    'Юридическая информация 2 риска',
    'История эксплуатации 1 особенность',
    'Текстовые заметки 3 записи',
  ]);
  const [overrides, expenses] = groups;
  overrides!.focus();
  await userEvent.keyboard('[Space]');
  expect(overrides).toHaveAttribute('aria-expanded', 'false');
  expect(overrides).toHaveFocus();
  expect(expenses).toHaveAttribute('aria-expanded', 'true');
  const controlled = document.getElementById(overrides!.getAttribute('aria-controls')!);
  expect(controlled).not.toBeVisible();
  const toggle = editor.getByRole('button', { name: 'Свернуть всё' });
  toggle.focus();
  await userEvent.keyboard('{Enter}');
  expect(editor.getAllByRole('button', { expanded: false })).toHaveLength(groups.length);
  expect(toggle).toHaveAccessibleName('Развернуть всё');
  await userEvent.keyboard('[Space]');
  expect(editor.getAllByRole('button', { expanded: true })).toHaveLength(groups.length);
  expect(controlled).toBeVisible();
});

it('shows only saved groups and retains explicitly clear checks for other cars', async () => {
  const mazda = within(await openDemoRecords('Mazda 6'));
  expect(mazda.getAllByRole('button', { expanded: true })).toHaveLength(8);
  expect(mazda.queryByRole('button', { name: /^Уточнения .*/ })).not.toBeInTheDocument();
  expect(mazda.getByRole('button', { name: 'Тех. состояние Без замечаний' })).toBeVisible();
  expect(
    mazda.getByRole('button', { name: 'Юридическая информация Риски не обнаружены' }),
  ).toBeVisible();
});

it('shows only the empty guidance for a car without saved records', async () => {
  renderDemo();
  fireEvent.click(await waitForRole('button', { name: 'Добавить информацию' }));
  const kia = within(await waitForRole('dialog', { name: 'Kia Optima' }));
  expect(kia.getByRole('heading', { name: 'Добавьте информацию об автомобиле' })).toBeVisible();
  expect(kia.queryByRole('button', { expanded: true })).not.toBeInTheDocument();
  expect(kia.queryByRole('button', { name: 'Свернуть всё' })).not.toBeInTheDocument();
});

it('opens the exact body part, editable characteristic and legal category from the overview', async () => {
  const editor = within(await openDemoRecords());
  const navigation = within(editor.getByRole('navigation', { name: 'Разделы записей' }));
  const back = navigation.getByRole('button', { name: 'Все записи' });
  const body = overviewGroup(editor, /^Состояние кузова/);
  await userEvent.click(body.getByRole('button', { name: 'Задний бампер' }));
  const part = editor.getByRole('combobox', { name: 'Деталь кузова' });
  expect(part).toHaveValue('rear-bumper');
  expect(part).toHaveFocus();
  await userEvent.click(back);
  const overrides = overviewGroup(editor, /^Уточнения/);
  await userEvent.click(overrides.getByRole('button', { name: 'Пробег' }));
  expect(editor.getByRole('combobox', { name: 'Характеристика' })).toHaveValue('mileage_km');
  await userEvent.click(back);
  const legal = overviewGroup(editor, /^Юридическая информация/);
  await userEvent.click(legal.getByRole('button', { name: 'Проблемы с документами' }));
  const category = editor.getByRole('checkbox', { name: 'Проблемы с документами' });
  expect(category).toBeChecked();
  expect(category).toHaveFocus();
});

it('selects the same body part by SVG keyboard controls and by the dropdown', async () => {
  const widget = await openDemoRecords();
  const editor = within(widget);
  await userEvent.click(editor.getByRole('button', { name: 'Состояние кузова' }));
  const selector = () => editor.getByRole('combobox', { name: 'Деталь кузова' });
  const diagram = editor.getByRole('group', { name: 'Детали кузова' });
  const mini = document.querySelector('button[aria-label^="Состояние кузова · Toyota Camry"] svg');
  expect(mini).toBeInTheDocument();
  const states = (svg: Element) =>
    Array.from(svg.querySelectorAll('[data-part-id]'), (part) => [
      part.getAttribute('data-part-id'),
      part.getAttribute('data-state'),
    ]);
  expect(states(diagram)).toHaveLength(13);
  expect(states(diagram)).toEqual(states(mini!));
  expect(diagram.querySelector('[data-part-id="rear-bumper"]')).toHaveAttribute(
    'data-state',
    'repair',
  );
  const hood = within(diagram).getByRole('button', { name: /^Капот,/ });
  hood.focus();
  await userEvent.keyboard('{Enter}');
  expect(hood).toHaveAttribute('aria-pressed', 'true');
  expect(selector()).toHaveValue('hood');
  expect(hood.querySelector('[data-part-feedback=focus]')).toBeInTheDocument();
  await userEvent.selectOptions(selector(), 'front-left-door');
  const door = within(diagram).getByRole('button', { name: /^Передняя левая дверь,/ });
  expect(door).toHaveAttribute('aria-pressed', 'true');
  expect(door).toHaveAttribute('data-state', 'painted');
  expect(hood).toHaveAttribute('aria-pressed', 'false');
  expect(selector()).toHaveFocus();
});

it('shows each lost defect once and retains its related expense in the confirmation', async () => {
  const widget = await openDemoRecords();
  const editor = within(widget);
  await userEvent.click(editor.getByRole('button', { name: 'Тех. состояние' }));
  await userEvent.click(editor.getByRole('radio', { name: 'Без замечаний' }));
  const dialog = within(
    await waitForRole('dialog', { name: 'Изменить результат проверки?' }),
  );
  expect(dialog.getAllByText('Износ сайлентблоков')).toHaveLength(1);
  expect(dialog.getByText(/Связанный расход · 12\s000/)).toBeVisible();
  expect(dialog.getByText(/Связанный расход · Без суммы/)).toBeVisible();
  expect(dialog.getByText(/2\s237\s000.*2\s225\s000/)).toBeVisible();
});

it('preserves a dirty note on navigation and a failed save, then restores it after reload', async () => {
  const app = render(<App config={config} />);
  await screen.findByText('Добавьте первый автомобиль');
  await add(990000001);
  const opener = await waitForRole('button', { name: '+ Заметка' });
  await userEvent.click(opener);
  const editor = await waitForRole('dialog', { name: 'Toyota Camry' });
  const text = within(editor).getByRole('textbox', { name: 'Текст заметки' });
  fireEvent.change(text, { target: { value: 'Осмотреть.\n\nПроверить ещё раз.' } });
  await userEvent.click(within(editor).getByRole('button', { name: 'Расходы' }));
  const dirtyDialog = screen.getByRole('dialog', { name: 'Есть несохранённые изменения' });
  await userEvent.click(
    within(dirtyDialog).getByRole('button', { name: 'Продолжить редактирование' }),
  );
  expect(text).toHaveValue('Осмотреть.\n\nПроверить ещё раз.');

  server.use(
    http.post(
      config.baseUrl + '/api/cars/:id/notes',
      () => HttpResponse.json({ code: 'internal_error', message: 'Test failure' }, { status: 500 }),
      { once: true },
    ),
  );
  const save = within(editor).getByRole('button', { name: 'Сохранить заметку' });
  await userEvent.click(save);
  expect(await within(editor).findByRole('alert')).toHaveTextContent(
    'Не удалось сохранить изменения',
  );
  expect(text).toHaveValue('Осмотреть.\n\nПроверить ещё раз.');
  await userEvent.click(save);
  await waitFor(() => expect(text).not.toBeInTheDocument());
  await userEvent.click(within(editor).getByRole('button', { name: 'Закрыть диалог' }));
  expect(await waitForRole('button', { name: 'Текстовые (1)' })).toBeVisible();

  app.unmount();
  render(<App config={config} />);
  expect(await waitForRole('button', { name: 'Текстовые (1)' })).toBeVisible();
  await userEvent.click(screen.getByRole('button', { name: 'Текстовые (1)' }));
  expect(
    await within(screen.getByRole('dialog')).findByText(/Осмотреть.*Проверить/s),
  ).toBeVisible();
});

it('requests one confirmation for removing a car and focuses the import after deletion', async () => {
  render(<App config={config} />);
  await screen.findByText('Добавьте первый автомобиль');
  const field = screen.getByRole('textbox', { name: 'Ссылка на объявление' });
  await add(990000001);
  await waitForRole('link', { name: 'Toyota Camry' });
  await add(990000002);
  await waitForRole('link', { name: 'Mazda 6' });
  const remove = await waitForRole('button', { name: 'Удалить Toyota Camry' });
  await userEvent.click(remove);
  const dialog = await waitForRole('dialog', { name: 'Удалить автомобиль?' });
  expect(screen.getAllByRole('dialog')).toHaveLength(1);
  const cancel = within(dialog).getByRole('button', { name: 'Отмена' });
  expect(cancel).toHaveFocus();
  await userEvent.click(cancel);
  expect(remove).toHaveFocus();
  await userEvent.click(remove);
  const opened = await waitForRole('dialog', { name: 'Удалить автомобиль?' });
  await userEvent.click(within(opened).getByRole('button', { name: 'Удалить' }));
  await waitFor(() => expect(screen.queryByRole('link', { name: 'Toyota Camry' })).toBeNull());
  const viewport = screen.getByRole('region', { name: 'Таблица сравнения' }).parentElement!;
  expect(viewport.style.getPropertyValue('--car-fill')).toBe('0.5');
  expect(viewport.style.getPropertyValue('--car-count')).toBe('1');
  expect(screen.getByRole('link', { name: 'Mazda 6' })).toBeVisible();

  await userEvent.click(screen.getByRole('button', { name: 'Удалить Mazda 6' }));
  const last = await waitForRole('dialog', { name: 'Удалить автомобиль?' });
  await userEvent.click(within(last).getByRole('button', { name: 'Удалить' }));
  expect(await screen.findByText('Добавьте первый автомобиль')).toBeVisible();
  expect(screen.getByText(/^Добавляйте автомобили по ссылке/)).toBeVisible();
  expect(screen.getByRole('textbox', { name: 'Ссылка на объявление' })).toBe(field);
  await waitFor(() => expect(field).toHaveFocus());
});

it('keeps the existing table and link through a failed compact import and retries the same request', async () => {
  renderDemo();
  const table = await waitForRole('table', { name: 'Сравнение автомобилей' });
  let releaseFailure!: () => void;
  const pendingFailure = new Promise<void>((resolve) => {
    releaseFailure = resolve;
  });
  let firstKey: string | null = null;
  server.use(
    http.post(
      config.baseUrl + '/api/cars/import',
      async ({ request }) => {
        firstKey = request.headers.get('Idempotency-Key');
        await pendingFailure;
        return HttpResponse.json(
          { code: 'internal_error', message: 'Test failure' },
          { status: 500 },
        );
      },
      { once: true },
    ),
  );

  const field = screen.getByRole('textbox', { name: 'Ссылка на объявление' });
  const formElement = field.closest('form')!;
  const form = within(formElement);
  const url = 'https://auto.drom.ru/demo/990000006.html';
  fireEvent.change(field, { target: { value: url } });
  fireEvent.click(form.getByRole('button', { name: 'Добавить' }));
  try {
    expect(await waitForRole('button', { name: 'Добавляем…' }, formElement)).toBeDisabled();
    expect(field).toHaveValue(url);
    expect(table).toBeVisible();
  } finally {
    releaseFailure();
  }
  const alert = await waitForRole('alert');
  expect(alert).toHaveTextContent('Не удалось загрузить объявление');
  expect(field).toHaveValue(url);
  expect(table).toBeInTheDocument();
  let retryKey: string | null = null;
  server.use(
    http.post(
      config.baseUrl + '/api/cars/import',
      ({ request }) => {
        retryKey = request.headers.get('Idempotency-Key');
      },
      { once: true },
    ),
  );
  fireEvent.click(form.getByRole('button', { name: 'Добавить' }));
  expect(await waitForRole('link', { name: 'Nissan X-Trail' })).toBeVisible();
  expect(firstKey).toBeTruthy();
  expect(retryKey).toBe(firstKey);
  expect(field).toHaveValue('');
  expect(alert).not.toBeInTheDocument();
});

it('reports a rejected cached session and creates another only after an explicit action', async () => {
  let count = 0;
  server.use(
    http.post(
      config.baseUrl + '/api/session',
      () => {
        count++;
        return HttpResponse.json({ token: 'mock-invalid', token_type: 'bearer' }, { status: 201 });
      },
      { once: true },
    ),
  );
  render(<App config={config} />);
  expect(await screen.findByText('Сессия больше не доступна')).toBeVisible();
  expect(count).toBe(1);
  await userEvent.click(screen.getByRole('button', { name: 'Начать новую сессию' }));
  expect(await screen.findByText('Добавьте первый автомобиль')).toBeVisible();
});

it('opens provisional negotiation from the table, saves zero discount and removes the overview entry', async () => {
  renderDemo();
  const disclosure = await screen.findByText('Итоговая стоимость', {
    selector: 'th[scope="row"] > button',
  });
  const table = within(disclosure.closest('table')!);
  fireEvent.click(disclosure);
  const title = table.getByText('Цена после переговоров', { selector: 'th[scope="row"]' });
  const row = within(title.closest('tr')!);
  fireEvent.click(row.getByText(/2\s250\s000/, { selector: 'button' }));
  const widget = await waitForRole('dialog', { name: 'Toyota Camry' });
  const modal = within(widget);
  const input = modal.getByLabelText('Цена после переговоров, ₽');
  await waitFor(() => expect(input).toHaveFocus(), { container: widget });
  expect(modal.getByText('Предварительный ориентир для торга')).toBeVisible();
  expect(modal.getByRole('heading', { name: 'Предварительная оценка предложения' })).toBeVisible();
  expect(modal.getByRole('button', { name: '1 расход без суммы' })).toBeVisible();
  fireEvent.change(input, { target: { value: '2300001' } });
  expect(modal.getByText('Цена не должна превышать цену объявления')).toBeVisible();
  const save = modal.getByRole('button', { name: 'Сохранить' });
  expect(save).toBeDisabled();
  fireEvent.change(input, { target: { value: '2300000' } });
  expect(save).toBeEnabled();
  fireEvent.click(save);
  expect(await row.findByText(/2\s300\s000/, { selector: 'button' })).toBeVisible();

  const nav = within(modal.getByRole('navigation'));
  fireEvent.click(nav.getByRole('button', { name: 'Все записи' }));
  const savedPrice = () =>
    overviewGroup(modal, /^Цена и торг/).getByRole('button', {
      name: /Цена после переговоров Скидка продавца 0 ₽/,
    });
  expect(savedPrice()).toBeVisible();
  fireEvent.click(nav.getByRole('button', { name: 'Преимущества' }));
  expect(modal.queryByText('Торг с продавцом')).not.toBeInTheDocument();
  fireEvent.click(nav.getByRole('button', { name: 'Все записи' }));
  fireEvent.click(savedPrice());
  const remove = modal.getByText('Удалить указанную цену', { selector: 'button' });
  fireEvent.click(remove);
  await waitFor(() => expect(remove).not.toBeInTheDocument(), { container: widget });
  expect(screen.getAllByRole('dialog')).toHaveLength(1);
  fireEvent.click(nav.getByRole('button', { name: 'Все записи' }));
  expect(modal.queryByRole('heading', { name: 'Цена и торг' })).toBeNull();
  expect(modal.getByRole('heading', { name: /^Преимущества/ })).toBeVisible();
});

it.each(['revision_conflict', 'replay_invalidated'])(
  'refreshes on %s and keeps the draft until an explicit new save',
  async (code) => {
    const modal = within(await openDemoRecords());
    fireEvent.click(
      within(modal.getByRole('navigation')).getByRole('button', { name: 'Цена и торг' }),
    );
    const input = modal.getByLabelText('Цена после переговоров, ₽');
    const current = demoCars('seeded');
    const original = current[0]!;
    const newest = {
      ...original,
      revision: original.revision + 1,
      negotiation: { negotiated_price: 2260000, seller_discount: 40000 },
      economy: { ...original.economy, purchase_price: 2260000, target_price_gap: -53000 },
    };
    let refreshes = 0;
    const attempts: Array<[string | null, string | null, unknown]> = [];
    server.use(
      http.get(config.baseUrl + '/api/cars', () => {
        refreshes++;
        return HttpResponse.json([newest, ...current.slice(1)]);
      }),
      http.put(config.baseUrl + '/api/cars/:id/negotiation', async ({ request }) => {
        attempts.push([
          request.headers.get('Idempotency-Key'),
          request.headers.get('X-Car-Revision'),
          await request.json(),
        ]);
        if (attempts.length === 1)
          return HttpResponse.json(
            { code, message: 'Conflict', current_revision: newest.revision },
            { status: 409 },
          );
        return HttpResponse.json({
          ...newest,
          revision: newest.revision + 1,
          negotiation: { negotiated_price: 2280000, seller_discount: 20000 },
        });
      }),
    );
    fireEvent.change(input, { target: { value: '2280000' } });
    fireEvent.click(modal.getByRole('button', { name: 'Сохранить' }));
    expect(
      await modal.findByText(
        code === 'replay_invalidated'
          ? /Результат предыдущего запроса недоступен/
          : /Данные изменились/,
      ),
    ).toBeVisible();
    expect(input).toHaveValue('2280000');
    expect(modal.getByText(/Скидка продавца 20\s000 ₽ \(по черновику\)/)).toBeVisible();
    expect(modal.getByText('По сохранённой цене').parentElement).toHaveTextContent(
      /53\s000 ₽ ниже ориентира для торга/,
    );
    expect(attempts).toHaveLength(1);
    expect(refreshes).toBeGreaterThan(0);
    fireEvent.click(modal.getByRole('button', { name: 'Сохранить' }));
    await waitFor(() => expect(attempts).toHaveLength(2));
    expect(attempts[1]![0]).not.toBe(attempts[0]![0]);
    expect(attempts[1]!.slice(1)).toEqual([String(newest.revision), { negotiated_price: 2280000 }]);
  },
);

it.each([
  ['ДТП', 'Не обнаружено', 'Обнаружены ДТП', 'Добавить ДТП', 'Описание повреждений (необязательно)'],
  ['Тех. состояние', 'Без замечаний', 'Обнаружены недостатки', 'Добавить недостаток', 'Название недостатка'],
])('saves the first record atomically and leaves status unchanged on cancellation in %s', async (section, clear, found, addLabel, fieldLabel) => {
  render(<App config={config} />);
  await screen.findByText('Добавьте первый автомобиль');
  await add(990000001);
  await userEvent.click(await waitForRole('button', { name: 'Добавить информацию' }));
  const widget = within(await waitForRole('dialog', { name: 'Toyota Camry' }));
  await userEvent.click(widget.getByRole('button', { name: section }));
  expect(widget.queryByRole('button', { name: addLabel })).not.toBeInTheDocument();
  expect(widget.queryByRole('button', { name: 'Сохранить' })).not.toBeInTheDocument();
  await userEvent.click(widget.getByRole('radio', { name: clear }));
  await waitFor(() => expect(widget.getByRole('radio', { name: clear })).toBeChecked());
  await userEvent.click(widget.getByRole('radio', { name: found }));
  expect(widget.getByRole('radio', { name: clear })).toBeChecked();
  await userEvent.click(widget.getByRole('button', { name: 'Отмена' }));
  expect(widget.getByRole('radio', { name: clear })).toBeChecked();
  expect(widget.queryByRole('textbox', { name: fieldLabel })).not.toBeInTheDocument();
  await userEvent.click(widget.getByRole('radio', { name: found }));
  fireEvent.change(widget.getByRole('textbox', { name: fieldLabel }), { target: { value: 'Синтетическая запись' } });
  await userEvent.click(widget.getByRole('button', { name: 'Сохранить' }));
  await waitFor(() => expect(widget.getByRole('radio', { name: found })).toBeChecked());
  expect(widget.getByRole('button', { name: addLabel })).toBeVisible();
});

it.each(badges)('shows server-backed money actions for $id', async (vector) => {
  const car = demoCars('economy')[0]!;
  car.expenses = vector.expenses.map((expense, index) => ({
    ...expense, id: String(index), origin: 'body_repair', title: 'Работы', body_part_id: 'hood',
    technical_defect_id: null, source_comment: null,
  }));
  car.benefits = vector.benefits.map((benefit, index) => ({
    ...benefit, id: String(index), origin: 'automatic', title: 'Преимущество', source_key: 'body_clear',
  }));
  Object.assign(car.economy, vector.economy, {
    red_tag_amount: vector.economy.expenses_total, green_tag_amount: vector.economy.benefits_total,
  });
  const open = vi.fn();
  render(<ComparisonTable cars={[car]} open={open} scrollRef={{ current: null }} />);
  const row = comparisonRow(within(screen.getByRole('table')), 'Итоговая стоимость');
  const scope = within(row);
  const expense = scope.getByRole('button', { name: (name) =>
    name.replace(/[\u00a0\u202f]/g, ' ').startsWith(vector.expected.expensesLabel + ' · Расходы ·') });
  const benefit = scope.getByRole('button', { name: (name) =>
    name.replace(/[\u00a0\u202f]/g, ' ').startsWith(vector.expected.benefitsLabel + ' · Преимущества ·') });
  const disclosure = scope.getByRole('button', { name: 'Итоговая стоимость' });
  const unknown = vector.economy.unpriced_expense_count;
  const verifyLabels = () => {
    const tooltip = 'Расходы без суммы не входят в числовой итог';
    if (unknown > 0) {
      expect(scope.getByText('Предварительный итог')).toHaveAttribute('title', tooltip);
      expect(expense).toHaveAccessibleName(new RegExp(` · ${unknown} расход.* без суммы$`));
    } else {
      expect(scope.queryByText('Предварительный итог')).not.toBeInTheDocument();
      expect(scope.queryByTitle(tooltip)).not.toBeInTheDocument();
    }
    if (vector.expected.expensesSecondary) {
      expect(expense).toHaveTextContent(vector.expected.expensesSecondary);
    } else {
      expect(expense).not.toHaveTextContent('не оценено');
      if (unknown > 0) expect(expense).toHaveAttribute('title', '1 расход без суммы');
    }
  };
  verifyLabels();
  await userEvent.click(disclosure);
  expect(disclosure).toHaveAttribute('aria-expanded', 'true');
  verifyLabels();
  await userEvent.click(disclosure);
  await userEvent.click(expense);
  expect(open).toHaveBeenLastCalledWith(car, { section: 'expenses' });
  await userEvent.click(benefit);
  expect(open).toHaveBeenLastCalledWith(car, { section: 'benefits' });
  expect(scope.getByRole('button', { name: 'Итоговая стоимость' })).toHaveAttribute('aria-expanded', 'false');
});
