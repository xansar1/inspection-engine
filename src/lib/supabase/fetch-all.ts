type PageResult<Row> = {
  data: Row[] | null;
  error: { message: string } | null;
};

const PAGE_SIZE = 1000;
const IDS_PER_REQUEST = 50;

// Supabase silently caps each response (1,000 rows by default), so large
// lookups are read page by page. Queries must use a stable, unique order.
// The loop ends on an empty page because the server cap may be below PAGE_SIZE.
export async function fetchAllRowsForIds<Row>(
  ids: readonly string[],
  fetchPage: (
    idChunk: string[],
    from: number,
    to: number
  ) => PromiseLike<PageResult<Row>>
): Promise<{ data: Row[]; error: { message: string } | null }> {
  const rows: Row[] = [];

  for (let start = 0; start < ids.length; start += IDS_PER_REQUEST) {
    const idChunk = ids.slice(start, start + IDS_PER_REQUEST);
    let from = 0;

    while (true) {
      const { data, error } = await fetchPage(
        idChunk,
        from,
        from + PAGE_SIZE - 1
      );
      if (error) return { data: [], error };
      if (!data || data.length === 0) break;
      rows.push(...data);
      from += data.length;
    }
  }

  return { data: rows, error: null };
}
