import { lazy, Suspense } from 'react';
import { Navigate, Route, Routes } from 'react-router';
import { AppLayout } from './layouts/AppLayout';
import { SessionBoundary } from '@/entities/session/SessionBoundary';
import ComparisonPage from '@/pages/comparison/ComparisonPage';
import type { AppConfig } from '@/shared/config/env';
import { Spinner } from '@/shared/ui';

const UiKitPage = import.meta.env.DEV ? lazy(() => import('@/pages/ui-kit/UiKitPage')) : null;

export function AppRoutes({ config }: { config: AppConfig }) {
  return (
    <Routes>
      <Route element={<AppLayout />}>
        <Route element={<SessionBoundary config={config} />}>
          <Route index element={<ComparisonPage />} />
        </Route>
        {UiKitPage && (
          <Route
            path="ui-kit"
            element={
              <Suspense fallback={<Spinner />}>
                <UiKitPage />
              </Suspense>
            }
          />
        )}
        <Route path="*" element={<Navigate to="/" replace />} />
      </Route>
    </Routes>
  );
}
