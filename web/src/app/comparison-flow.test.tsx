import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { http, HttpResponse } from 'msw';
import { setupServer } from 'msw/node';
import { afterAll, afterEach, beforeAll, beforeEach, expect, it } from 'vitest';
import { mvpHandlers } from '@/mocks/mvp-handlers';
import { App } from './App';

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

async function add(id: number) {
  const field = screen.getByRole('textbox', { name: 'Ссылка на объявление' });
  await userEvent.clear(field);
  fireEvent.change(field, { target: { value: `https://auto.drom.ru/demo/${id}.html` } });
  await userEvent.click(screen.getByRole('button', { name: 'Добавить' }));
}

it('starts empty, imports two cars, preserves independent disclosures and namespaces all SVGs', async () => {
  render(<App config={config} />);
  expect(await screen.findByText('Добавьте первый автомобиль')).toBeVisible();
  expect(screen.getByRole('button', { name: 'Добавить' })).toBeDisabled();
  await add(990000001);
  expect(await screen.findByRole('link', { name: 'Toyota Camry' })).toBeVisible();
  await add(990000003);
  expect(await screen.findByRole('link', { name: 'Kia Optima' })).toBeVisible();
  const notes = screen.getByRole('button', { name: 'Заметки' });
  const economy = screen.getByRole('button', { name: 'Итоговая стоимость' });
  const features = screen.getByRole('button', { name: 'Дополнительные характеристики' });
  for (const control of [notes, economy, features]) {
    control.focus();
    await userEvent.keyboard('[Space]');
    expect(control).toHaveAttribute('aria-expanded', 'true');
  }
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
  expect(await screen.findByRole('alert')).toHaveTextContent('Этот автомобиль уже добавлен');
  expect(screen.getAllByRole('columnheader')).toHaveLength(3);
});

it('preserves a dirty note on navigation and a failed save, then restores it after reload', async () => {
  const app = render(<App config={config} />);
  await screen.findByText('Добавьте первый автомобиль');
  await add(990000001);
  const opener = await screen.findByRole('button', { name: '+ Заметка' });
  await userEvent.click(opener);
  const editor = await screen.findByRole('dialog', { name: 'Toyota Camry' });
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
  expect(await screen.findByRole('button', { name: 'Текстовые (1)' })).toBeVisible();

  app.unmount();
  render(<App config={config} />);
  expect(await screen.findByRole('button', { name: 'Текстовые (1)' })).toBeVisible();
  await userEvent.click(screen.getByRole('button', { name: 'Текстовые (1)' }));
  expect(
    await within(screen.getByRole('dialog')).findByText(/Осмотреть.*Проверить/s),
  ).toBeVisible();
});

it('requests one confirmation for removing a car and focuses the import after deletion', async () => {
  render(<App config={config} />);
  await screen.findByText('Добавьте первый автомобиль');
  await add(990000001);
  const remove = await screen.findByRole('button', { name: 'Удалить Toyota Camry' });
  await userEvent.click(remove);
  const dialog = await screen.findByRole('dialog', { name: 'Удалить автомобиль?' });
  expect(screen.getAllByRole('dialog')).toHaveLength(1);
  const cancel = within(dialog).getByRole('button', { name: 'Отмена' });
  expect(cancel).toHaveFocus();
  await userEvent.click(cancel);
  expect(remove).toHaveFocus();
  await userEvent.click(remove);
  const opened = await screen.findByRole('dialog', { name: 'Удалить автомобиль?' });
  await userEvent.click(within(opened).getByRole('button', { name: 'Удалить' }));
  expect(await screen.findByText('Добавьте первый автомобиль')).toBeVisible();
  await waitFor(() =>
    expect(screen.getByRole('textbox', { name: 'Ссылка на объявление' })).toHaveFocus(),
  );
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
