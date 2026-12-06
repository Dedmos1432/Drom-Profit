import styles from './Header.module.css';

export function Header() {
  return (
    <header className={styles.header}>
      <div className={styles.brand}>
        <span>Дром</span> Профит
      </div>
    </header>
  );
}
