import { readFile } from 'node:fs/promises';
import { resolve } from 'node:path';
import { describe, expect, it } from 'vitest';
import comparison from '../../../shared/fixtures/comparison-six.json';
import negative from '../../../shared/fixtures/negative-total.json';
import { imageSrc } from '@/entities/vehicle/photos';
import { demoCars } from './demo';

describe('mock demo scenarios', () => {
  it('prepares five or six models and preserves the seven agreed economic examples', async () => {
    const seeded = demoCars('seeded');
    const showcase = demoCars('showcase');
    expect(seeded).toHaveLength(5);
    expect(showcase.slice(0, 5)).toEqual(seeded);
    expect(showcase.map(({ economy }) => economy.comparison_total)).toEqual(
      comparison.map(({ economy }) => economy.comparison_total),
    );
    expect(showcase.map(({ economy }) => economy.acquisition_cost)).toEqual(
      comparison.map(({ economy }) => economy.acquisition_cost),
    );
    expect(demoCars('negative')[0]?.economy.comparison_total).toBe(
      negative.economy.comparison_total,
    );
    expect(demoCars('empty')).toEqual([]);
    expect(new Set(showcase.map((car) => car.listing.image_url)).size).toBe(6);
    for (const car of showcase) {
      expect(car.listing.characteristics.mileage_km).toEqual(expect.any(Number));
      expect(car.listing.characteristics.trim).toEqual(expect.any(String));
      const photo = imageSrc(car.listing.image_url);
      expect(photo).toMatch(/^\/demo\/vehicles\/[a-z\d-]+\.jpg$/);
      const image = await readFile(resolve('public', '.' + photo));
      expect(image.subarray(0, 2).toString('hex')).toBe('ffd8');
    }
    expect(showcase[5]?.notes[0]?.text.length).toBeGreaterThan(200);
  });

  it('supports all Camry widgets and keeps edits isolated from the baseline', () => {
    const camry = demoCars('seeded')[0]!;
    expect(camry).toMatchObject({
      listing: {
        description_status: 'available',
        characteristics: { mileage_km: 125000 },
      },
      effective_characteristics: { mileage_km: 148000 },
      report_url: 'https://reports.example.test/demo/toyota-camry',
      accident_status: 'found',
      technical_status: 'found',
      negotiation: { negotiated_price: 2250000, seller_discount: 50000 },
      economy: {
        green_tag_amount: 50000,
        expenses_total: 37000,
        benefits_total: 50000,
        comparison_total: 2237000,
        unpriced_expense_count: 1,
      },
    });
    expect(camry.notes.length).toBe(3);
    expect(camry.body_parts).toHaveLength(13);
    camry.listing.characteristics.mileage_km = 10;
    expect(demoCars('seeded')[0]?.listing.characteristics.mileage_km).toBe(125000);
    expect(comparison[0]?.report_url).toBeNull();
  });
  it('keeps exact approved HTTPS photo origins usable offline', () => {
    for (const host of ['s12.auto.drom.ru', 's31.auto.drom.ru', 's.auto.drom.ru']) {
      const fixtureUrl = 'https://' + host + '/synthetic.jpg';
      expect(imageSrc(fixtureUrl)).toBe(fixtureUrl);
      expect(imageSrc('http://' + host + '/synthetic.jpg')).toBeNull();
    }
  });

  it('provides A, B and provisional and nonpositive targets for visual checks', () => {
    const cars = demoCars('economy');
    expect(cars.slice(0, 2).map((car) => car.economy.comparison_total)).toEqual([1000000, 890000]);
    expect(cars.some((car) => car.economy.is_provisional)).toBe(true);
    expect(cars.some((car) => car.economy.target_purchase_price <= 0)).toBe(true);
  });
});
