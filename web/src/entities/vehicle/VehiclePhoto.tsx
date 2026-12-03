import { CarFront } from 'lucide-react';
import { useState } from 'react';
import { classes } from '@/shared/lib/classes';
import { imageSrc } from './photos';
import styles from './VehiclePhoto.module.css';

export function VehiclePhoto({
  value,
  className,
  alt = '',
  onUnavailable,
}: {
  value: string | null;
  className?: string;
  alt?: string;
  onUnavailable?: (url: string) => void;
}) {
  const url = imageSrc(value);
  const [failed, setFailed] = useState<string | null>(null);

  return url && failed !== url ? (
    <img
      className={classes(styles.photo, className)}
      alt={alt}
      src={url}
      loading="lazy"
      referrerPolicy="no-referrer"
      title={
        url.startsWith(import.meta.env.BASE_URL + 'demo/')
          ? 'Демонстрационное фото модели'
          : undefined
      }
      onError={() => {
        setFailed(url);
        onUnavailable?.(value ?? url);
      }}
    />
  ) : (
    <span
      role="img"
      aria-label="Нет фотографии"
      data-photo-placeholder=""
      className={classes(styles.photo, styles.placeholder, className)}
    >
      <CarFront aria-hidden="true" size={28} />
    </span>
  );
}
