import React, { useState, useEffect, useCallback } from 'react';
import { MainLayout } from './layouts/MainLayout';
import { DashboardPage } from './pages/DashboardPage';
import { UsersPage } from './pages/UsersPage';
import { EnrollmentPage } from './pages/EnrollmentPage';
import { HistoryPage } from './pages/HistoryPage';
import { HardwarePage } from './pages/HardwarePage';
import { SettingsPage } from './pages/SettingsPage';
import { useWebSocket } from './hooks/useWebSocket';
import { getHardwareStatus } from './services/api';
import { HardwareStatus, User, VerificationResult, WebSocketMessage } from './types';

export function App() {
  const [activePage, setActivePage] = useState<string>('dashboard');
  const [hardwareStatus, setHardwareStatus] = useState<HardwareStatus | null>(null);
  const [lastEvent, setLastEvent] = useState<WebSocketMessage | null>(null);
  const [lastAuthResult, setLastAuthResult] = useState<VerificationResult | null>(null);
  const [reEnrollTarget, setReEnrollTarget] = useState<User | null>(null);

  const refreshHardwareStatus = useCallback(async () => {
    try {
      const data = await getHardwareStatus();
      setHardwareStatus(data);
    } catch {
      // ignore
    }
  }, []);

  useEffect(() => {
    refreshHardwareStatus();
    const interval = setInterval(refreshHardwareStatus, 3000);
    return () => clearInterval(interval);
  }, [refreshHardwareStatus]);

  const handleWsEvent = useCallback(
    (event: WebSocketMessage) => {
      setLastEvent(event);

      if (
        event.event === 'DOOR_STATE_CHANGED' ||
        event.event === 'DOOR_COUNTDOWN_TICK' ||
        event.event === 'INITIAL_STATUS'
      ) {
        refreshHardwareStatus();
      }
    },
    [refreshHardwareStatus]
  );

  const { isConnected } = useWebSocket(handleWsEvent);

  const handleStartReEnroll = (user: User) => {
    setReEnrollTarget(user);
    setActivePage('enroll');
  };

  const handleNavigate = (page: string) => {
    if (page !== 'enroll') {
      setReEnrollTarget(null);
    }
    setActivePage(page);
  };

  const renderActivePage = () => {
    switch (activePage) {
      case 'dashboard':
        return (
          <DashboardPage
            hardwareStatus={hardwareStatus}
            lastWsEvent={lastEvent}
            persistedAuthResult={lastAuthResult}
            onAuthResultChange={setLastAuthResult}
          />
        );
      case 'users':
        return (
          <UsersPage
            onNavigateToEnroll={() => {
              setReEnrollTarget(null);
              setActivePage('enroll');
            }}
            onReEnrollUser={handleStartReEnroll}
          />
        );
      case 'enroll':
        return (
          <EnrollmentPage
            prefillUser={reEnrollTarget}
            onEnrollmentComplete={() => {
              setReEnrollTarget(null);
              setActivePage('users');
            }}
          />
        );
      case 'history':
        return <HistoryPage />;
      case 'hardware':
        return <HardwarePage lastWsEvent={lastEvent} />;
      case 'settings':
        return <SettingsPage />;
      default:
        return (
          <DashboardPage
            hardwareStatus={hardwareStatus}
            lastWsEvent={lastEvent}
            persistedAuthResult={lastAuthResult}
            onAuthResultChange={setLastAuthResult}
          />
        );
    }
  };

  return (
    <MainLayout
      activePage={activePage}
      onNavigate={handleNavigate}
      isWsConnected={isConnected}
      hardwareStatus={hardwareStatus}
    >
      {renderActivePage()}
    </MainLayout>
  );
}

export default App;
