import partial from '../../../shared/fixtures/import-clean-partial.json';
import importSnapshots from '../../../shared/fixtures/import-snapshots.json';
import comparison from '../../../shared/fixtures/comparison-six.json';
import negative from '../../../shared/fixtures/negative-total.json';
import vectors from '../../../shared/proposals/negotiation-2.0.0/vectors.json';
import type { Car, Schema } from '@/entities/comparison/contract';
import type { AppConfig } from '@/shared/config/env';
import { mockEconomy, project } from './aggregate';

export const demoSnapshots = importSnapshots as Schema['ListingSnapshot'][];
const snapshotsById = new Map(demoSnapshots.map((listing) => [listing.listing_id, listing]));

const profiles: Record<string, { report?: string; note?: Schema['Note'] }> = {
  '990000001': { report: 'toyota-camry' },
  '990000002': {
    note: {
      id: '32d88471-7060-448f-90a0-7054b60c9348',
      title: 'Перед осмотром',
      text: 'Уточнить, какие работы выполнялись на последнем ТО.',
    },
  },
  '990000004': { report: 'honda-accord' },
  '990000006': {
    note: {
      id: 'ea701ac9-1ed3-4f82-b711-c112eac3362d',
      title: 'Что уточнить при повторном осмотре автомобиля',
      text: 'Сопоставить интервалы обслуживания в сервисной книжке, заказ-нарядах и отчёте. Записать, какие работы нужно сделать сразу после покупки и какие можно запланировать позже.\n\nНа тест-драйве отдельно проверить работу климатической установки, зеркал и обогревов. Уточнить, входят ли в комплект второй ключ и багажные аксессуары.',
    },
  },
};

// Shared 1.0 examples still supply the non-economic records for the demo.
type CarRecords = Omit<Car, 'negotiation' | 'economy' | 'body_parts' | 'body_summary' | 'defects'> & {
  body_parts: (Omit<Schema['BodyPart'], 'work_kind'> & { work_kind?: Schema['BodyPart']['work_kind'] })[];
  body_summary: Omit<Schema['BodySummary'], 'replacement_required_count'> & { replacement_required_count?: number };
  defects: (Omit<Schema['Defect'], 'requires_remediation'> & { requires_remediation?: boolean })[];
};

export function upgradeDemoRecords(records: CarRecords) {
  return {
    ...records,
    body_parts: records.body_parts.map((part) => ({
      ...part, work_kind: part.work_kind === undefined ? (part.repair_required ? 'repair' : null) : part.work_kind,
    })),
    body_summary: { replacement_required_count: 0, ...records.body_summary },
    defects: records.defects.map((defect) => ({ ...defect, requires_remediation: defect.requires_remediation ?? true })),
  };
}

function createDemoCar(records: CarRecords, price: number | null = null): Car {
  const data = {
    ...upgradeDemoRecords(structuredClone(records)),
    negotiation: { negotiated_price: price, seller_discount: null },
  };
  return { ...data, economy: mockEconomy(data) };
}

export const cleanDemoCar = createDemoCar(partial as CarRecords);

const economicExamples = [
  'A',
  'B',
  'no_negotiation_above',
  'negotiated_without_discount',
  'one_unpriced_expense_and_valid_negotiation',
  'negative_comparison',
  'negative_target',
  'negotiated_equal_to_target',
];

function economicDemoCars(): Car[] {
  return economicExamples.map((name, index) => {
    const example = vectors.economy.find((vector) => vector.name === name)!;
    const input = example.input;
    const base = (comparison as CarRecords[])[index % comparison.length]!;
    const listingId = String(990000101 + index);
    const photo = snapshotsById.get(base.listing.listing_id)!.image_url!;
    const car = createDemoCar(
      {
        ...cleanDemoCar,
        id: `da1c3738-4907-5e53-b41f-dcdac9ebd${listingId.slice(-3)}`,
        listing: {
          ...base.listing,
          model:
            index === 5
              ? base.listing.model + ' Комплектация с расширенным пакетом'
              : base.listing.model,
          listing_id: listingId,
          listing_url: 'https://auto.drom.ru/demo/' + listingId + '.html',
          price: input.listing_price,
          market_valuation: input.market_valuation,
          image_url: photo,
          image_urls: [photo],
        },
        expenses: input.expenses.map((item, position) => ({
          ...item,
          id: `d0000000-0000-4000-8000-00000000${index}1${position}0`,
          title: 'Необходимые вложения',
          origin: 'manual',
          body_part_id: null,
          technical_defect_id: null,
          source_comment: null,
        })),
        benefits: input.benefits.map((item, position) => ({
          ...item,
          id: `d0000000-0000-4000-8000-00000000${index}2${position}0`,
          title: 'Дополнительная комплектация',
          origin: 'manual',
          source_key: null,
        })),
      },
      input.negotiated_price,
    );
    if (!project(car)) throw new Error('Invalid economic seed for ' + name);
    return car;
  });
}

export function demoCars(scenario: AppConfig['scenario']): Car[] {
  if (scenario === 'economy') return economicDemoCars();
  if (scenario === 'negative') return [createDemoCar(negative as CarRecords)];
  if (scenario !== 'seeded' && scenario !== 'showcase') return [];
  return (comparison as CarRecords[]).slice(0, scenario === 'seeded' ? 5 : 6).map((fixture) => {
    const car = createDemoCar(
      fixture,
      fixture.listing.listing_id === '990000001' ? 2_250_000 : null,
    );
    const listing = snapshotsById.get(car.listing.listing_id);
    if (!listing) throw new Error('Missing demo snapshot for ' + car.listing.listing_id);
    const profile = profiles[listing.listing_id];
    car.listing = structuredClone(listing);
    if (profile?.report) car.report_url = 'https://reports.example.test/demo/' + profile.report;
    if (profile?.note && !car.notes.length) car.notes.push({ ...profile.note });
    if (!project(car)) throw new Error('Invalid economic seed for ' + listing.listing_id);
    return car;
  });
}
