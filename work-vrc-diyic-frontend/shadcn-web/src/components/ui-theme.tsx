"use client";

// 这个文件把官方基础色主题写进 html 的 data-theme，并让所有页面共享同一份选择状态。
import * as React from "react";
import {
  DEFAULT_THEME,
  isThemeId,
  THEME_IDS,
  UI_THEME_EVENT,
  UI_THEME_STORAGE_KEY,
  type ThemeId,
} from "@/lib/themes";

function subscribe(callback: () => void) {
  const onStorage = (event: StorageEvent) => {
    if (event.key === UI_THEME_STORAGE_KEY) callback();
  };
  window.addEventListener(UI_THEME_EVENT, callback);
  window.addEventListener("storage", onStorage);
  return () => {
    window.removeEventListener(UI_THEME_EVENT, callback);
    window.removeEventListener("storage", onStorage);
  };
}

function getSnapshot(): ThemeId {
  try {
    const value = window.localStorage.getItem(UI_THEME_STORAGE_KEY);
    return isThemeId(value) ? value : DEFAULT_THEME;
  } catch {
    return DEFAULT_THEME;
  }
}

function getServerSnapshot(): ThemeId {
  return DEFAULT_THEME;
}

function applyTheme(theme: ThemeId) {
  if (THEME_IDS.includes(theme)) {
    document.documentElement.dataset.theme = theme;
  }
}

export function useUiTheme() {
  const theme = React.useSyncExternalStore(subscribe, getSnapshot, getServerSnapshot);

  const setTheme = React.useCallback((next: ThemeId) => {
    try {
      window.localStorage.setItem(UI_THEME_STORAGE_KEY, next);
    } catch {
      // 隐私模式不影响当前页面切换，只是下次打开会回到默认主题。
    }
    applyTheme(next);
    window.dispatchEvent(new Event(UI_THEME_EVENT));
  }, []);

  return { theme, setTheme };
}
