import { useState, useEffect, useRef } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { Plus, Pencil, Trash2, Download, Upload, ChevronLeft, ChevronRight, SlidersHorizontal, Star, Eye, MoreVertical } from 'lucide-react'
import api from '../api'
import ImportModal from '../components/ImportModal'
import AddCardModal from '../components/AddCardModal'
import EditCardModal from '../components/EditCardModal'
import CardImageModal from '../components/CardImageModal'
import ConfirmModal from '../components/ConfirmModal'
import { useIsMobile } from '../hooks/useIsMobile'
import { downloadFile } from '../utils/downloadFile';
import CONDITION_MULTIPLIERS from '../constants';
import { useCurrency } from '../hooks/useCurrency'
import { useAuth } from '../hooks/useAuth'
import { useLocations, locationNameMap } from '../hooks/useLocations'
import { formatPrice, resolvePrice } from '../utils/currency'

function getPrice(entry, currency, market) {
  const base = resolvePrice(entry.card, currency, entry.foil, market)
  if (!base) return null
  const multiplier = CONDITION_MULTIPLIERS[entry.condition] ?? 1.0
  return (base * multiplier).toFixed(2)
}

function getPriceColor(entry) {
  return entry.foil ? 'var(--foil)' : 'var(--gold)'
}

export default function Collection() {

  useEffect(() => { document.title = 'Collection - OpenMTG' }, [])

  const qc = useQueryClient();
  const isMobile = useIsMobile();
  const [search, setSearch] = useState('');
  const [showAdd, setShowAdd] = useState(false);
  const [showImport, setShowImport] = useState(false);
  const [editing, setEditing] = useState(null);
  const [viewingCard, setViewingCard] = useState(null);
  const [selectedIds, setSelectedIds] = useState(new Set());
  const [showColMenu, setShowColMenu] = useState(false);
  const [colMenuAlign, setColMenuAlign] = useState('right');
  const colMenuBtnRef = useRef(null);
  const [openMenuId, setOpenMenuId] = useState(null);
  const [confirmAction, setConfirmAction] = useState(null);
  const { currency, market } = useCurrency()
  const { showroomEnabled, locationsEnabled } = useAuth()
  const { locations } = useLocations()
  const locationNames = locationNameMap(locations)
  const [locationFilter, setLocationFilter] = useState('all')

  const openColMenu = () => {
    if (colMenuBtnRef.current) {
      const rect = colMenuBtnRef.current.getBoundingClientRect();
      setColMenuAlign(rect.left < window.innerWidth / 2 ? 'left' : 'right');
    }
    setShowColMenu(v => !v);
  };
  const [visibleCols, setVisibleCols] = useState({
    image: true, card: true,
    set:       !isMobile,
    qty:       true,
    condition: !isMobile,
    price:     true,
    location:  !isMobile && locationsEnabled,
    notes:     !isMobile && !locationsEnabled,
  });
  const toggleCol = (col) => setVisibleCols(prev => ({ ...prev, [col]: !prev[col] }));

  const [sortBy, setSortBy] = useState(null);
  const [sortOrder, setSortOrder] = useState('asc');

  const [filters, setFilters] = useState({
    colors: [],
    foil: null,
    rarity: [],
    favoritesOnly: false,
  });

  const [perPage, setPerPage] = useState(20);
  const [currentPage, setCurrentPage] = useState(1);

  const { data: entries = [], isLoading } = useQuery({
    queryKey: ['collection'],
    queryFn: () => api.get('/collection').then(r => r.data),
    staleTime: Infinity,
  });

  const remove = useMutation({
    mutationFn: (id) => api.delete(`/collection/${id}`),
    onSuccess: () => qc.invalidateQueries(['collection']),
  });

  const bulkRemove = useMutation({
    mutationFn: (ids) => Promise.all([...ids].map(id => api.delete(`/collection/${id}`))),
    onSuccess: () => { qc.invalidateQueries(['collection']); setSelectedIds(new Set()) },
  });

  const toggleFavorite = useMutation({
    mutationFn: (entry) => api.patch(`/collection/${entry.id}`, { is_favorite: !entry.is_favorite }),
    onSuccess: () => qc.invalidateQueries(['collection']),
  })

  const toggleShowroom = useMutation({
    mutationFn: (entry) => api.patch(`/collection/${entry.id}`, { in_showroom: !entry.in_showroom }),
    onSuccess: () => qc.invalidateQueries(['collection']),
  });

  const toggleSelect = (id) => setSelectedIds(prev => {
    const next = new Set(prev)
    if (next.has(id)) next.delete(id); else next.add(id)
    return next
  });

  const totalValue = entries.reduce((sum, e) => {
    const price = getPrice(e, currency, market);
    return sum + (price ? parseFloat(price) * e.quantity : 0);
  }, 0);

  const searchScore = (entry, q) => {
    const name = entry.card.name.toLowerCase()
    const set = (entry.card.set_name || '').toLowerCase()
    if (name === q)          return 0
    if (name.startsWith(q))  return 1
    if (name.includes(q))    return 2
    if (set.startsWith(q))   return 3
    if (set.includes(q))     return 4
    return 5
  }

  const COLOR_MAP = { White: 'W', Red: 'R', Green: 'G', Blue: 'U', Black: 'B' };

  const activeLocationFilter = locations.some(l => String(l.id) === locationFilter) ? locationFilter : 'all'

  let displayedEntries = entries
  .filter(entry => {
    if (filters.colors.length > 0) {
      const cardColors = (entry.card.colors || '').split('');
      const selectedColors = filters.colors.map(fc => COLOR_MAP[fc]);
      if (!cardColors.some(c => selectedColors.includes(c))) return false;
    }

    if (filters.foil !== null && entry.foil !== filters.foil) return false;
    if (filters.favoritesOnly && !entry.is_favorite) return false;
    if (activeLocationFilter !== 'all' && String(entry.location_id) !== activeLocationFilter) return false;

    if (filters.rarity.length > 0 && !filters.rarity.map(r => r.toLowerCase()).includes(entry.card.rarity)) return false;

    if (search) {
      const q = search.toLowerCase()
      const nameMatch = entry.card.name.toLowerCase().includes(q)
      const setMatch = (entry.card.set_name || '').toLowerCase().includes(q)
      if (!nameMatch && !setMatch) return false
    }

    return true;
  })
  .sort((a, b) => {
    if (search) {
      const q = search.toLowerCase()
      const scoreDiff = searchScore(a, q) - searchScore(b, q)
      if (scoreDiff !== 0) return scoreDiff
    }
    if (!sortBy) return 0;
    if (sortBy === 'price') {
      const priceA = parseFloat(getPrice(a, currency, market)) || 0;
      const priceB = parseFloat(getPrice(b, currency, market)) || 0;
      return sortOrder === 'asc' ? priceA - priceB : priceB - priceA;
    }
    if (sortBy === 'name') {
      const nameA = a.card.name.toLowerCase();
      const nameB = b.card.name.toLowerCase();
      return sortOrder === 'asc' ? nameA.localeCompare(nameB) : nameB.localeCompare(nameA);
    }
    return 0;
  });

  const paginatedEntries = perPage === 'ALL'
  ? displayedEntries
  : displayedEntries.slice((currentPage - 1) * perPage, currentPage * perPage);

  const totalPages = perPage === 'ALL' ? 1 : Math.ceil(displayedEntries.length / perPage);

  const allOnPageSelected = paginatedEntries.length > 0 && paginatedEntries.every(e => selectedIds.has(e.id));

  const commitGoto = (val) => {
    const p = Math.min(Math.max(parseInt(val) || 1, 1), totalPages)
    setCurrentPage(p)
  }

  const toggleSelectAll = () => {
    if (allOnPageSelected) {
      setSelectedIds(prev => { const next = new Set(prev); paginatedEntries.forEach(e => next.delete(e.id)); return next })
    } else {
      setSelectedIds(prev => { const next = new Set(prev); paginatedEntries.forEach(e => next.add(e.id)); return next })
    }
  };

  return (
    <div>
    <div className="page-header">
    <div>
    <h1>Collection</h1>
    <div className="page-subtitle">
    {entries.length} entries | Est. value{' '}
    <span style={{ color: 'var(--gold)' }}>{formatPrice(totalValue, currency, market)}</span>
    </div>
    </div>

    <div className="flex-gap">
    <div style={{ position: 'relative' }}>
      <button ref={colMenuBtnRef} className="btn btn-ghost btn-sm" onClick={openColMenu} title="Choose columns">
        <SlidersHorizontal size={15} />
      </button>
      {showColMenu && (
        <>
          <div className="col-menu-backdrop" onClick={() => setShowColMenu(false)} />
          <div className="col-menu-dropdown" style={{ [colMenuAlign]: 0 }}>
            {[
              ['image',     'Image'],
              ['card',      'Name/Cost/Type'],
              ['set',       'Set'],
              ['qty',       'Quantity'],
              ['condition', 'Condition'],
              ['price',     'Price'],
              ...(locationsEnabled ? [['location', 'Location']] : []),
              ['notes',     'Notes'],
            ].map(([key, label]) => (
              <label key={key} className="col-menu-label">
                <input type="checkbox" checked={visibleCols[key]} onChange={() => toggleCol(key)} style={{ width: 'auto' }} />
                {label}
              </label>
            ))}
          </div>
        </>
      )}
    </div>
    <button className="btn btn-ghost btn-sm" onClick={() => downloadFile('/export/collection/csv', 'collection.csv')}>
    <Download size={15} /> CSV
    </button>
    <button className="btn btn-ghost btn-sm" onClick={() => downloadFile('/export/collection/json', 'collection.json')}>
    <Download size={15} /> JSON
    </button>
    <button className="btn btn-ghost btn-sm" onClick={() => setShowImport(true)}>
    <Upload size={16} /><span className="mobile-hide"> Import</span>
    </button>
    <button className="btn btn-primary btn-sm" onClick={() => setShowAdd(true)}>
    <Plus size={16} /><span className="mobile-hide"> Add Card</span>
    </button>
    </div>
    </div>

    <div className="search-bar">
    <input
    placeholder="Filter by card name or set release"
    value={search}
    onChange={e => { setSearch(e.target.value); setCurrentPage(1); }}
    />
    </div>

    {isLoading && <div className="loading">Loading collection</div>}
    {!isLoading && entries.length === 0 && (
      <div className="empty-state">
        <p>There are no cards in your collection.</p>
      </div>
    )}

    {entries.length > 0 && (
      <>
      <div className="pagination-row">
      <div>
      <label>
      Show:&nbsp;
      <select value={perPage} onChange={e => {
        const val = e.target.value === 'ALL' ? 'ALL' : parseInt(e.target.value);
        setPerPage(val);
        setCurrentPage(1);
      }}>
      {[10, 20, 50, 100, 500, 'ALL'].map(size => (
        <option key={size} value={size}>{size}</option>
      ))}
      </select>
      </label>
      </div>

      {perPage !== 'ALL' && (
        <div className="pagination-controls">
          <button className="btn btn-ghost btn-sm" onClick={() => setCurrentPage(p => Math.max(p - 1, 1))} disabled={currentPage === 1}><ChevronLeft size={16} /></button>
          <input
            key={currentPage}
            type="text"
            inputMode="numeric"
            defaultValue={currentPage}
            onBlur={e => commitGoto(e.target.value)}
            onKeyDown={e => e.key === 'Enter' && commitGoto(e.target.value)}
            className="pagination-input"
          />
          <span style={{ fontSize: '0.875rem' }}>/ {totalPages}</span>
          <button className="btn btn-ghost btn-sm" onClick={() => setCurrentPage(p => Math.min(p + 1, totalPages))} disabled={currentPage === totalPages}><ChevronRight size={16} /></button>
        </div>
      )}
      </div>

      <div className="filter-bar">

      <div className="filter-group">
      <span>Color:</span>
      {[
        { name: 'Red',   hex: '#D3202A' },
        { name: 'White', hex: '#F9FAF4' },
        { name: 'Black', hex: '#A69F9D' },
        { name: 'Green', hex: '#00733E' },
        { name: 'Blue',  hex: '#0E68AB' },
      ].map(color => (
        <button
        key={color.name}
        onClick={() =>
          setFilters(f => ({
            ...f,
            colors: f.colors.includes(color.name)
            ? f.colors.filter(c => c !== color.name)
            : [...f.colors, color.name],
          }))
        }
        className={`filter-swatch${filters.colors.includes(color.name) ? ' active' : ''}`}
        style={{ background: color.hex }}
        />
      ))}
      </div>

      <div className="filter-group">
      <span>Rarity:</span>
      {[
        { name: 'Common', hex: '#111111' },
        { name: 'Uncommon', hex: '#C0C0C0' },
        { name: 'Rare', hex: '#FFD700' },
        { name: 'Mythic', hex: '#FF8C00' },
      ].map(r => (
        <button
        key={r.name}
        onClick={() =>
          setFilters(f => ({
            ...f,
            rarity: f.rarity.includes(r.name)
            ? f.rarity.filter(x => x !== r.name)
            : [...f.rarity, r.name],
          }))
        }
        className={`filter-swatch${filters.rarity.includes(r.name) ? ' active' : ''}`}
        style={{ background: r.hex }}
        />
      ))}
      </div>

      {isMobile && <div className="filter-line-break" />}

      <div className="filter-foil-group">
      {[
        { label: 'All', value: null },
        { label: 'Foil', value: true },
        { label: 'Non-Foil', value: false }
      ].map(option => {
        const isSelected = filters.foil === option.value;
        return (
          <button
          key={option.label}
          onClick={() => setFilters(f => ({ ...f, foil: option.value }))}
          className={`btn btn-ghost btn-sm${isSelected ? ' filter-foil-btn active' : ''}`}
          >
          {option.label}
          </button>
        );
      })}
      </div>

      <button
        className={`btn btn-ghost btn-sm${filters.favoritesOnly ? ' filter-fav-active' : ''}`}
        onClick={() => setFilters(f => ({ ...f, favoritesOnly: !f.favoritesOnly }))}
        title="Show favorites only"
      >
        <Star size={14} fill={filters.favoritesOnly ? 'var(--gold)' : 'none'} />
        <span className="mobile-hide"> Favorites</span>
      </button>

      <div className="filter-group">
      <span>Sort</span>
      <select value={sortBy || ''} onChange={e => setSortBy(e.target.value || null)}>
      <option value="">None</option>
      <option value="price">Price</option>
      <option value="name">Name</option>
      </select>
      {sortBy && <button onClick={() => setSortOrder(o => o === 'asc' ? 'desc' : 'asc')}>{sortOrder === 'asc' ? '↑' : '↓'}</button>}
      </div>

      {locationsEnabled && (
        <div className="filter-group">
        <span>Location</span>
        <select value={activeLocationFilter} onChange={e => { setLocationFilter(e.target.value); setCurrentPage(1); }}>
        <option value="all">All</option>
        {locations.map(l => <option key={l.id} value={String(l.id)}>{l.name}</option>)}
        </select>
        </div>
      )}

      {selectedIds.size > 0 && (
        <div className="selection-bar">
          <span className="selection-count">{selectedIds.size} selected</span>
          <button className="btn btn-danger btn-sm"
            onClick={() => setConfirmAction({
              message: `Remove ${selectedIds.size} card(s)?`,
              onConfirm: () => { bulkRemove.mutate(selectedIds); setConfirmAction(null); }
            })}
            disabled={bulkRemove.isPending}>
            <Trash2 size={14} /> {bulkRemove.isPending ? 'Removing' : 'Remove Selected'}
          </button>
          <button className="btn btn-ghost btn-sm" onClick={() => setSelectedIds(new Set())}>Clear</button>
        </div>
      )}
      </div>

      <table className="table">
      <thead>
      <tr>
      {visibleCols.image && <th></th>}
      {visibleCols.card && <th>Card</th>}
      {visibleCols.set && <th>Set</th>}
      {visibleCols.qty && <th>Qty</th>}
      {visibleCols.condition && <th>Condition</th>}
      {visibleCols.price && <th>Price</th>}
      {locationsEnabled && visibleCols.location && <th>Location</th>}
      {visibleCols.notes && <th>Notes</th>}
      <th style={{ textAlign: 'right' }}>
        <input type="checkbox" checked={allOnPageSelected} onChange={toggleSelectAll} className="input-check" />
      </th>
      </tr>
      </thead>
      <tbody>
      {paginatedEntries.map(entry => (
        <tr key={entry.id}>
        {visibleCols.image && (
          <td style={{ width: 40 }}>
          {entry.card.image_uri && (
            <img src={entry.card.image_uri} alt={entry.card.name}
              className="collection-card-img"
              onClick={() => setViewingCard(entry.card)} />
          )}
          </td>
        )}
        {visibleCols.card && (
          <td>
          <div className="collection-card-name">{entry.card.name}</div>
          <div className="text-muted-xs">
          {entry.card.mana_cost} | {entry.card.type_line}
          </div>
          </td>
        )}
        {visibleCols.set && (
          <td className="text-muted-sm">
          {entry.card.set_name}<br />#{entry.card.collector_number}
          </td>
        )}
        {visibleCols.qty && (
          <td>
          {entry.quantity}
          {entry.in_decks > 0 && (
            <div className="price-note">{entry.in_decks} in decks</div>
          )}
          </td>
        )}
        {visibleCols.condition && (
          <td>
          <span className={`badge badge-${entry.condition.toLowerCase()}`}>{entry.condition}</span>
          {entry.foil && <span className="badge badge-foil" style={{ marginLeft: 4 }}>Foil</span>}
          {entry.on_loan && <span className="badge badge-loan" style={{ marginLeft: 4 }}>On Loan</span>}
          </td>
        )}
        {visibleCols.price && (
          <td className="price-cell" style={{ color: getPriceColor(entry) }}>
            {getPrice(entry, currency, market) ? (
              <>
                {formatPrice(parseFloat(getPrice(entry, currency, market)), currency, market)}
                {entry.condition !== 'NM' && (
                  <div className="price-note">{entry.condition} adj.</div>
                )}
                {entry.foil && resolvePrice(entry.card, currency, true, market) && (
                  <div className="price-note">foil</div>
                )}
              </>
            ) : '-'}
          </td>
        )}
        {locationsEnabled && visibleCols.location && (
          <td className="text-muted-sm">{locationNames[entry.location_id] ?? ''}</td>
        )}
        {visibleCols.notes && (
          <td className="collection-notes-cell">{entry.notes}</td>
        )}
        <td>
        <div className="flex-gap" style={{ justifyContent: 'flex-end' }}>
        {isMobile ? (
          <div style={{ position: 'relative' }}>
            <button className="btn btn-ghost btn-sm"
              onClick={() => setOpenMenuId(openMenuId === entry.id ? null : entry.id)}>
              <MoreVertical size={14} />
            </button>
            {openMenuId === entry.id && (
              <>
                <div className="action-menu-backdrop" onClick={() => setOpenMenuId(null)} />
                <div className="action-menu">
                  <button className="btn btn-ghost action-menu-btn"
                    style={{ color: entry.is_favorite ? 'var(--gold)' : undefined }}
                    onClick={() => { toggleFavorite.mutate(entry); setOpenMenuId(null); }}>
                    <Star size={14} fill={entry.is_favorite ? 'var(--gold)' : 'none'} />
                    {entry.is_favorite ? 'Unfavorite' : 'Favorite'}
                  </button>
                  {showroomEnabled && (
                    <button className="btn btn-ghost action-menu-btn"
                      style={{ color: entry.in_showroom ? 'var(--accent)' : undefined }}
                      onClick={() => { toggleShowroom.mutate(entry); setOpenMenuId(null); }}>
                      <Eye size={14} />
                      {entry.in_showroom ? 'Remove from Showroom' : 'Add to Showroom'}
                    </button>
                  )}
                  <button className="btn btn-ghost action-menu-btn"
                    onClick={() => { setEditing(entry); setOpenMenuId(null); }}>
                    <Pencil size={14} /> Edit
                  </button>
                  <button className="btn btn-danger action-menu-btn"
                    onClick={() => {
                      setOpenMenuId(null);
                      setConfirmAction({
                        message: 'Remove this card?',
                        onConfirm: () => { remove.mutate(entry.id); setConfirmAction(null); }
                      });
                    }}>
                    <Trash2 size={14} /> Delete
                  </button>
                </div>
              </>
            )}
          </div>
        ) : (
          <>
            <button className="btn btn-ghost btn-sm" onClick={() => toggleFavorite.mutate(entry)}
              title={entry.is_favorite ? 'Remove from favorites' : 'Add to favorites'}
              style={{ color: entry.is_favorite ? 'var(--gold)' : undefined }}>
              <Star size={14} fill={entry.is_favorite ? 'var(--gold)' : 'none'} />
            </button>
            {showroomEnabled && (
              <button className="btn btn-ghost btn-sm" onClick={() => toggleShowroom.mutate(entry)}
                title={entry.in_showroom ? 'Remove from showroom' : 'Add to showroom'}
                style={{ color: entry.in_showroom ? 'var(--accent)' : undefined }}>
                <Eye size={14} />
              </button>
            )}
            <button className="btn btn-ghost btn-sm" onClick={() => setEditing(entry)}><Pencil size={14} /></button>
            <button className="btn btn-danger btn-sm"
              onClick={() => setConfirmAction({
                message: 'Remove this card?',
                onConfirm: () => { remove.mutate(entry.id); setConfirmAction(null); }
              })}>
              <Trash2 size={14} />
            </button>
          </>
        )}
        <input type="checkbox" checked={selectedIds.has(entry.id)} onChange={() => toggleSelect(entry.id)} className="input-check" />
        </div>
        </td>
        </tr>
      ))}
      </tbody>
      </table>
      </>
    )}

    {showAdd && <AddCardModal onClose={() => setShowAdd(false)} />}
    {editing && <EditCardModal entry={editing} onClose={() => setEditing(null)} />}
    {showImport && <ImportModal onClose={() => setShowImport(false)} />}
    {viewingCard && <CardImageModal card={viewingCard} onClose={() => setViewingCard(null)} />}
    {confirmAction && (
      <ConfirmModal
        message={confirmAction.message}
        onConfirm={confirmAction.onConfirm}
        onCancel={() => setConfirmAction(null)}
      />
    )}
    </div>
  );
}
