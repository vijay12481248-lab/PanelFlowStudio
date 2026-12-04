/**
 * Ambient type definitions for Chrome Extension APIs used by PanelFlow Bridge
 */

declare namespace chrome {
  namespace runtime {
    interface Port {
      name: string;
      onMessage: {
        addListener(callback: (message: any, port: Port) => void): void;
      };
      onDisconnect: {
        addListener(callback: (port: Port) => void): void;
      };
      postMessage(message: any): void;
      disconnect(): void;
    }

    interface MessageSender {
      tab?: tabs.Tab;
      frameId?: number;
      id?: string;
      url?: string;
    }

    const lastError: { message?: string } | undefined;

    function connectNative(application: string): Port;
    function sendMessage(
      message: any,
      responseCallback?: (response: any) => void
    ): void;
    const onMessage: {
      addListener(
        callback: (
          message: any,
          sender: MessageSender,
          sendResponse: (response?: any) => void
        ) => boolean | void
      ): void;
    };
  }

  namespace tabs {
    interface Tab {
      id?: number;
      index: number;
      windowId: number;
      highlighted: boolean;
      active: boolean;
      pinned: boolean;
      url?: string;
      title?: string;
      status?: string;
    }

    interface TabChangeInfo {
      status?: string;
      url?: string;
      pinned?: boolean;
    }

    function query(queryInfo: {
      active?: boolean;
      currentWindow?: boolean;
      url?: string | string[];
    }): Promise<Tab[]>;

    function create(createProperties: {
      url?: string;
      active?: boolean;
    }): Promise<Tab>;

    function update(
      tabId: number,
      updateProperties: { active?: boolean; url?: string }
    ): Promise<Tab>;

    function get(tabId: number): Promise<Tab>;

    function sendMessage(
      tabId: number,
      message: any,
      responseCallback?: (response: any) => void
    ): void;

    const onUpdated: {
      addListener(
        callback: (tabId: number, changeInfo: TabChangeInfo, tab: Tab) => void
      ): void;
      removeListener(
        callback: (tabId: number, changeInfo: TabChangeInfo, tab: Tab) => void
      ): void;
    };

    const onRemoved: {
      addListener(
        callback: (tabId: number, removeInfo: { windowId: number; isWindowClosing: boolean }) => void
      ): void;
    };

    const onActivated: {
      addListener(
        callback: (activeInfo: { tabId: number; windowId: number }) => void
      ): void;
    };
  }

  namespace windows {
    function update(
      windowId: number,
      updateInfo: { focused?: boolean }
    ): Promise<any>;
  }

  namespace scripting {
    function executeScript(injection: {
      target: { tabId: number; allFrames?: boolean };
      files?: string[];
    }): Promise<any[]>;
  }

  namespace alarms {
    interface Alarm {
      name: string;
      scheduledTime: number;
      periodInMinutes?: number;
    }

    function create(name: string, alarmInfo: { periodInMinutes?: number }): void;

    const onAlarm: {
      addListener(callback: (alarm: Alarm) => void): void;
    };
  }

  namespace storage {
    interface StorageArea {
      get(keys?: string | string[] | Record<string, any>): Promise<Record<string, any>>;
      set(items: Record<string, any>): Promise<void>;
      remove(keys: string | string[]): Promise<void>;
    }

    const local: StorageArea;
    const session: StorageArea;
  }
}
