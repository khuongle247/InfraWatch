import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it } from 'vitest';
import Header from './Header.jsx';
import { EnvironmentFilterProvider } from '../contexts/EnvironmentFilterContext.jsx';

function renderHeader(dataSource) {
  return renderToStaticMarkup(
    <EnvironmentFilterProvider>
      <Header
        title="Environments"
        alerts={[]}
        bellOpen={false}
        onToggleBell={() => {}}
        onOpenMenu={() => {}}
        onRefresh={() => {}}
        dataSource={dataSource}
      />
    </EnvironmentFilterProvider>,
  );
}

describe('dashboard header data-source status', () => {
  it.each([
    ['demo', 'DEMO · MOCK DATA'],
    ['loading', 'CONNECTING BACKEND'],
    ['api', 'BACKEND API'],
    ['error', 'BACKEND API UNAVAILABLE'],
  ])('labels %s source without implying a different source', (dataSource, label) => {
    expect(renderHeader(dataSource)).toContain(label);
  });

  it('does not present mock notifications on API-backed pages', () => {
    const markup = renderHeader('api');

    expect(markup).not.toContain('DEMO · MOCK DATA');
    expect(markup).not.toContain('Xem cảnh báo mô phỏng');
  });
});
