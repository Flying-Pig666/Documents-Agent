/**
 * jsdom 测试环境补丁：antd Table 依赖 ResizeObserver，响应式观察依赖 matchMedia。
 * 只被本模块的 jsdom 测试引用，不进入生产包。
 */

export function installJsdomStubs(): void {
  const globalTarget = globalThis as unknown as {
    ResizeObserver?: unknown;
    matchMedia?: unknown;
  };

  if (globalTarget.ResizeObserver === undefined) {
    class ResizeObserverStub {
      observe(): void {}
      unobserve(): void {}
      disconnect(): void {}
    }
    globalTarget.ResizeObserver = ResizeObserverStub;
  }

  if (typeof window !== 'undefined' && typeof window.matchMedia !== 'function') {
    const matchMediaStub = (query: string): MediaQueryList =>
      ({
        matches: false,
        media: query,
        onchange: null,
        addListener: () => {},
        removeListener: () => {},
        addEventListener: () => {},
        removeEventListener: () => {},
        dispatchEvent: () => false,
      }) as unknown as MediaQueryList;
    Object.defineProperty(window, 'matchMedia', {
      writable: true,
      configurable: true,
      value: matchMediaStub,
    });
  }
}
