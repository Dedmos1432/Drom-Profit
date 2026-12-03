import comparison from '../../../shared/fixtures/comparison-six.json';
import negative from '../../../shared/fixtures/negative-total.json';
import type { Car, Schema } from '@/entities/comparison/contract';
import type { AppConfig } from '@/shared/config/env';
import { project } from './aggregate';

type DemoProfile = {
  photo: string;
  characteristics: Partial<Omit<Schema['OriginalCharacteristics'], 'sunroof'>>;
  description?: string;
  report?: string;
  note?: Schema['Note'];
};

const profiles: Record<string, DemoProfile> = {
  '990000001': {
    photo: 'camry-xv50-silver.jpg',
    characteristics: {
      body_type: 'Седан',
      trim: 'Элеганс',
      steering_side: 'left',
      fuel_type: 'Бензин',
      engine_volume_l: 2.5,
      power_hp: 180,
      transmission: 'Автомат',
      drive_type: 'Передний',
    },
    description:
      'Toyota Camry 2018 года. По объявлению пробег 125 000 км. Предлагаю посмотреть автомобиль во Владивостоке по предварительной договорённости.\n\n' +
      'Историю обслуживания и документы покажу на осмотре. Проверку можно провести в выбранном вами сервисе.',
    report: 'toyota-camry',
  },
  '990000002': {
    photo: 'mazda6-gj.jpg',
    characteristics: {
      year: 2017,
      city: 'Красноярск',
      mileage_km: 112000,
      owner_count: 2,
      body_type: 'Седан',
      trim: 'Active',
      steering_side: 'left',
      fuel_type: 'Бензин',
      engine_volume_l: 2,
      power_hp: 150,
      transmission: 'Автомат',
      drive_type: 'Передний',
    },
    description:
      'Mazda 6, два владельца. Осмотр в Красноярске по договорённости.\n\nСервисные документы покажу при встрече.',
    note: {
      id: '32d88471-7060-448f-90a0-7054b60c9348',
      title: 'Перед осмотром',
      text: 'Уточнить, какие работы выполнялись на последнем ТО.',
    },
  },
  '990000003': {
    photo: 'kia-optima-jf-2018.jpg',
    characteristics: {
      city: 'Хабаровск',
      mileage_km: 121500,
      body_type: 'Седан',
      trim: 'Luxe',
      steering_side: 'left',
      fuel_type: 'Бензин',
      engine_volume_l: 2,
      power_hp: 150,
      transmission: 'Автомат',
      drive_type: 'Передний',
    },
  },
  '990000004': {
    photo: 'accord-ix.jpg',
    characteristics: {
      year: 2016,
      city: 'Хабаровск',
      mileage_km: 130000,
      owner_count: 3,
      body_type: 'Седан',
      trim: 'Sport',
      steering_side: 'left',
      fuel_type: 'Бензин',
      engine_volume_l: 2.4,
      power_hp: 180,
      transmission: 'Вариатор',
      drive_type: 'Передний',
    },
    report: 'honda-accord',
  },
  '990000005': {
    photo: 'rav4-xa40.jpg',
    characteristics: {
      year: 2016,
      city: 'Новосибирск',
      mileage_km: 98000,
      owner_count: 2,
      body_type: 'Кроссовер',
      trim: 'Комфорт',
      steering_side: 'left',
      fuel_type: 'Бензин',
      engine_volume_l: 2,
      power_hp: 146,
      transmission: 'Вариатор',
      drive_type: 'Полный',
    },
    description:
      'Toyota RAV4 с полным приводом. Осмотр в Новосибирске.\n\nНа встрече можно сверить документы и комплектацию.',
  },
  '990000006': {
    photo: 'x-trail-t32.jpg',
    characteristics: {
      mileage_km: 101400,
      owner_count: 2,
      body_type: 'Кроссовер',
      trim: 'Комплектация XE с подогревом передних сидений, зеркал и ветрового стекла',
      steering_side: 'left',
      fuel_type: 'Бензин',
      engine_volume_l: 2,
      power_hp: 144,
      transmission: 'Вариатор',
      drive_type: 'Полный',
    },
    note: {
      id: 'ea701ac9-1ed3-4f82-b711-c112eac3362d',
      title: 'Что уточнить при повторном осмотре автомобиля',
      text: 'Сопоставить интервалы обслуживания в сервисной книжке, заказ-нарядах и отчёте. Записать, какие работы нужно сделать сразу после покупки и какие можно запланировать позже.\n\nНа тест-драйве отдельно проверить работу климатической установки, зеркал и обогревов. Уточнить, входят ли в комплект второй ключ и багажные аксессуары.',
    },
  },
};

export function demoCars(scenario: AppConfig['scenario']): Car[] {
  if (scenario === 'negative') return [structuredClone(negative as Car)];
  if (scenario !== 'seeded' && scenario !== 'showcase') return [];
  return (comparison as Car[]).slice(0, scenario === 'seeded' ? 5 : 6).map((fixture) => {
    const car = structuredClone(fixture);
    const { listing } = car;
    const profile = profiles[listing.listing_id];
    if (!profile) throw new Error('Missing demo profile for ' + listing.listing_id);
    listing.image_url = 'https://assets.example.test/demo/vehicles/' + profile.photo;
    listing.image_urls = [listing.image_url];
    Object.assign(listing.characteristics, profile.characteristics);
    if (profile.description) {
      listing.description_status = 'available';
      listing.description = profile.description;
    }
    if (profile.report) car.report_url = 'https://reports.example.test/demo/' + profile.report;
    if (profile.note && !car.notes.length) car.notes.push({ ...profile.note });
    if (!project(car)) throw new Error('Invalid economic seed for ' + listing.listing_id);
    return car;
  });
}
