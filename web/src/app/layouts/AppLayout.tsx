import { Outlet } from 'react-router';
import { Link } from '@/shared/ui';
import { Header } from '@/widgets/header/Header';
import styles from './AppLayout.module.css';

export function AppLayout() {
  return (
    <>
      <Link href="#main-content" className={styles.skip}>
        К основному содержимому
      </Link>
      <Header />
      <main id="main-content" tabIndex={-1} className={styles.main}>
        <Outlet />
      </main>
    </>
  );
}
