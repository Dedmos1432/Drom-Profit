import type { Car, Field, Part } from './contract';

const numbers = new Intl.NumberFormat('ru-RU', { maximumFractionDigits: 3 });
export const formatNumber = (value: number) => numbers.format(value);
export const rubles = (value: number) => formatNumber(value) + ' ₽';
export const plural = (value: number, singular: string, few: string, many: string) => {
  const end = value % 10;
  if (value % 100 >= 11 && value % 100 <= 14) return many;
  return end === 1 ? singular : end >= 2 && end <= 4 ? few : many;
};

export const carName = (car: Car) => [car.listing.brand, car.listing.model].join(' ');
export const carPlace = (car: Car) => {
  const { year, city } = car.effective_characteristics;
  return [year, city].filter((v) => v !== null).join(' · ');
};

export const fieldNames: Record<Field, string> = {
  year: 'Год выпуска',
  city: 'Город',
  mileage_km: 'Пробег',
  owner_count: 'Количество владельцев',
  body_type: 'Тип кузова',
  trim: 'Комплектация',
  sunroof: 'Люк',
  steering_side: 'Расположение руля',
  fuel_type: 'Тип двигателя',
  engine_volume_l: 'Объём двигателя',
  power_hp: 'Мощность двигателя',
  transmission: 'Коробка передач',
  drive_type: 'Привод',
};

export function characteristic(field: Field, value: string | number | null) {
  if (value === null) return 'Не указано';
  if (field === 'sunroof') return value === 'yes' ? 'Есть' : 'Нет';
  if (field === 'steering_side') return value === 'left' ? 'Левый' : 'Правый';
  if (typeof value !== 'number' || field === 'year') return String(value);
  const unit = { mileage_km: ' км', engine_volume_l: ' л', power_hp: ' л. с.' };
  return formatNumber(value) + (unit[field as keyof typeof unit] ?? '');
}

export const partNames: Record<Part['part_id'], string> = {
  'front-bumper': 'Передний бампер',
  hood: 'Капот',
  'front-left-fender': 'Переднее левое крыло',
  'front-right-fender': 'Переднее правое крыло',
  'rear-left-door': 'Задняя левая дверь',
  'front-right-door': 'Передняя правая дверь',
  'rear-right-door': 'Задняя правая дверь',
  'rear-left-fender': 'Заднее левое крыло',
  'rear-right-fender': 'Заднее правое крыло',
  roof: 'Крыша',
  'trunk-lid': 'Крышка багажника',
  'rear-bumper': 'Задний бампер',
  'front-left-door': 'Передняя левая дверь',
};

export const bodyStateLabels = {
  unchecked: 'Не проверено',
  original: 'Без замечаний',
  repair: 'Требуется ремонт / покраска',
  replace: 'Требуется замена',
  painted: 'Окрашена',
  replaced: 'Заменена',
} as const;

export const bodyStatus = {
  unchecked: 'Не проверено',
  original: 'Без окраски и замены',
  painted: 'Окрашена',
  replaced: 'Заменена',
};

export function isDemoListing(url: string) {
  const listing = URL.parse(url);
  return listing?.origin === 'https://auto.drom.ru' && /^\/demo\/[1-9][0-9]{0,11}\.html$/.test(listing.pathname);
}

export const legalLabels = {
  registration_restrictions: ['Ограничения на регистрационные действия', 'Ограничения'],
  pledge: ['Наличие залога', 'Залог'],
  arrest: ['Арест имущества', 'Арест'],
  wanted: ['Нахождение в розыске', 'Розыск'],
  document_issues: ['Проблемы с документами', 'Проблемы с документами'],
  other: ['Другое', 'Другие риски'],
} as const satisfies Record<NonNullable<Car['legal']['categories']>[number], readonly [string, string]>;

export const usageLabels = {
  taxi: ['Использование в такси', 'Такси'],
  carsharing: ['Использование в каршеринге', 'Каршеринг'],
  commercial: ['Коммерческая эксплуатация', 'Коммерческая эксплуатация'],
  driving_school: ['Эксплуатация в автошколе', 'Автошкола'],
  other: ['Другое', 'Другие особенности'],
} as const satisfies Record<NonNullable<Car['usage']['categories']>[number], readonly [string, string]>;

export type Section =
  | 'all'
  | 'overrides'
  | 'negotiation'
  | 'expenses'
  | 'benefits'
  | 'body'
  | 'technical'
  | 'accidents'
  | 'legal'
  | 'usage'
  | 'notes';
export type Entry = { section: Section; item?: string };
export const sectionNames: Record<Section, string> = {
  all: 'Все записи',
  overrides: 'Уточнения',
  negotiation: 'Цена и торг',
  expenses: 'Расходы',
  benefits: 'Преимущества',
  body: 'Состояние кузова',
  technical: 'Тех. состояние',
  accidents: 'ДТП',
  legal: 'Юридическая информация',
  usage: 'История эксплуатации',
  notes: 'Текстовые заметки',
};

export function externalUrl(value: string) {
  const url = URL.parse(value);
  if (!url || !['https:', 'http:'].includes(url.protocol) || url.username || url.password)
    return undefined;
  return url.href;
}
