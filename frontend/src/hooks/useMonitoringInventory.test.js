import { describe, expect, it } from 'vitest';
import {
  initialMonitoringInventoryState,
  monitoringInventoryReducer,
} from './useMonitoringInventory.js';

describe('monitoring inventory hook state', () => {
  it('represents disabled, loading and successful API states', () => {
    const data = {
      records: [{ id: 'node-1' }],
      pagination: { page: 1, page_size: 20, total_items: 1, total_pages: 1 },
      warnings: [],
    };

    expect(monitoringInventoryReducer(initialMonitoringInventoryState, {
      type: 'disabled',
    })).toEqual({ status: 'disabled', data: null, error: null });
    expect(monitoringInventoryReducer({ status: 'success', data, error: null }, {
      type: 'loading',
    })).toEqual(initialMonitoringInventoryState);
    expect(monitoringInventoryReducer(initialMonitoringInventoryState, {
      type: 'success',
      data,
    })).toEqual({ status: 'success', data, error: null });
  });

  it('clears stale inventory when an API request fails', () => {
    const error = new Error('Backend is unavailable.');

    expect(monitoringInventoryReducer({
      status: 'success',
      data: { records: [{ id: 'stale' }] },
      error: null,
    }, {
      type: 'error',
      error,
    })).toEqual({ status: 'error', data: null, error });
  });
});
