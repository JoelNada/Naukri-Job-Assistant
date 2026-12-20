import {
  flexRender,
  getCoreRowModel,
  getPaginationRowModel,
  getSortedRowModel,
  useReactTable,
  type ColumnDef,
  type SortingState,
  type VisibilityState,
} from "@tanstack/react-table";
import { ArrowDown, ArrowUp, ChevronLeft, ChevronRight, ChevronsUpDown, Columns3 } from "lucide-react";
import { useState, type ReactNode } from "react";
import { Dropdown, DropdownGroup, DropdownItem, DropdownPopover, DropdownTrigger } from "@/components/base/dropdown/dropdown";
import { Button, Choice } from "./kit";

/** Extra column settings the table reads from `meta`. */
export interface ColumnMeta {
  /** Name in the column picker and for screen readers when the header is not plain text. */
  label?: string;
  className?: string;
  /** The picker never hides this column. */
  fixed?: boolean;
}

interface DataTableProps<T> {
  data: T[];
  columns: ColumnDef<T, unknown>[];
  rowId: (row: T) => string;
  /** Rows per page; leave out to show every row (short lists such as the dashboard's). */
  pageSize?: number;
  initialSorting?: SortingState;
  /** Shows the column picker. */
  columnPicker?: boolean;
  /** Extra controls on the left of the bar above the table. */
  toolbar?: ReactNode;
  minWidth?: string;
  label: string;
}

const PAGE_SIZES = ["10", "25", "50", "100"];

/**
 * One table for the whole app (TanStack Table, BoardUI's table look): sortable headers, a column
 * picker and pages. Rows are plain table rows, so a page stays quick with thousands of jobs behind it.
 */
export function DataTable<T>({ data, columns, rowId, pageSize, initialSorting = [], columnPicker, toolbar, minWidth = "640px", label }: DataTableProps<T>) {
  const [sorting, setSorting] = useState<SortingState>(initialSorting);
  const [visibility, setVisibility] = useState<VisibilityState>({});
  const [pagination, setPagination] = useState({ pageIndex: 0, pageSize: pageSize ?? Number.MAX_SAFE_INTEGER });
  const table = useReactTable({
    data,
    columns,
    state: { sorting, columnVisibility: visibility, pagination },
    getRowId: rowId,
    onSortingChange: setSorting,
    onColumnVisibilityChange: setVisibility,
    onPaginationChange: setPagination,
    getCoreRowModel: getCoreRowModel(),
    getSortedRowModel: getSortedRowModel(),
    getPaginationRowModel: getPaginationRowModel(),
    // A status change re-sorts nothing and keeps the reader on the page they were on.
    autoResetPageIndex: false,
  });
  // The list can shrink under a filter: never sit on a page that no longer exists.
  const pages = Math.max(1, table.getPageCount());
  if (pagination.pageIndex >= pages) setPagination({ ...pagination, pageIndex: pages - 1 });

  const meta = (column: { columnDef: { meta?: unknown } }) => (column.columnDef.meta ?? {}) as ColumnMeta;
  const first = pagination.pageIndex * pagination.pageSize;
  const shown = table.getRowModel().rows.length;
  const paged = pageSize !== undefined && data.length > Math.min(...PAGE_SIZES.map(Number));

  return (
    <div className="flex min-w-0 flex-col gap-3">
      {(toolbar || columnPicker) && (
        <div className="flex flex-wrap items-center justify-between gap-2.5">
          <div className="flex flex-wrap items-center gap-2.5">{toolbar}</div>
          {columnPicker && (
            <Dropdown>
              <DropdownTrigger className="inline-flex h-9 items-center gap-2 rounded-lg px-3 text-sm font-medium text-ink ring-1 ring-line ring-inset hover:bg-paper">
                <Columns3 aria-hidden className="size-4" />Columns
              </DropdownTrigger>
              <DropdownPopover aria-label="Show or hide columns" placement="bottom end" variant="compact" className="w-52 text-ink">
                <DropdownGroup label="Show columns">
                  {table.getAllLeafColumns().filter((c) => c.getCanHide() && !meta(c).fixed).map((column) => (
                    <DropdownItem key={column.id} selected={column.getIsVisible()} onSelect={() => column.toggleVisibility()}>
                      {meta(column).label ?? column.id}
                    </DropdownItem>
                  ))}
                </DropdownGroup>
              </DropdownPopover>
            </Dropdown>
          )}
        </div>
      )}
      <div className="bui-table-scroller relative overflow-x-auto">
        <table aria-label={label} className="bui-table" style={{ minWidth }}>
          <thead>
            {table.getHeaderGroups().map((group) => (
              <tr key={group.id}>
                {group.headers.map((header) => {
                  const sorted = header.column.getIsSorted();
                  const content = flexRender(header.column.columnDef.header, header.getContext());
                  return (
                    <th
                      key={header.id}
                      scope="col"
                      aria-sort={sorted === "asc" ? "ascending" : sorted === "desc" ? "descending" : undefined}
                      className={`text-soft ${meta(header.column).className ?? ""}`}
                    >
                      {header.column.getCanSort() ? (
                        <button
                          type="button"
                          onClick={header.column.getToggleSortingHandler()}
                          className="-mx-1.5 inline-flex items-center gap-1 rounded px-1.5 py-0.5 hover:bg-line/60 hover:text-ink"
                        >
                          {content}
                          {sorted === "asc" ? <ArrowUp aria-hidden className="size-3.5" /> : sorted === "desc" ? <ArrowDown aria-hidden className="size-3.5" /> : <ChevronsUpDown aria-hidden className="size-3.5 opacity-50" />}
                        </button>
                      ) : content}
                    </th>
                  );
                })}
              </tr>
            ))}
          </thead>
          <tbody>
            {table.getRowModel().rows.map((row) => (
              <tr key={row.id} className="hover:bg-paper/60">
                {row.getVisibleCells().map((cell) => (
                  <td key={cell.id} className={meta(cell.column).className}>{flexRender(cell.column.columnDef.cell, cell.getContext())}</td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {paged && (
        <div className="flex flex-wrap items-center justify-between gap-3 text-sm text-soft">
          <p aria-live="polite">{shown ? `${first + 1}–${first + shown} of ${data.length}` : `0 of ${data.length}`}</p>
          <div className="flex items-center gap-2.5">
            <span id="rows-per-page">Rows per page</span>
            <Choice
              aria-labelledby="rows-per-page"
              value={String(pagination.pageSize)}
              onChange={(size) => setPagination({ pageIndex: 0, pageSize: Number(size) })}
              options={PAGE_SIZES.map((value) => ({ value, label: value }))}
              className="w-20"
            />
            <span className="mx-1 whitespace-nowrap">Page {pagination.pageIndex + 1} of {pages}</span>
            <Button variant="secondary" size="small" iconOnly aria-label="Previous page" leadingIcon={ChevronLeft} disabled={!table.getCanPreviousPage()} onClick={() => table.previousPage()} />
            <Button variant="secondary" size="small" iconOnly aria-label="Next page" leadingIcon={ChevronRight} disabled={!table.getCanNextPage()} onClick={() => table.nextPage()} />
          </div>
        </div>
      )}
    </div>
  );
}
