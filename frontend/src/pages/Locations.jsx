import { useEffect, useState } from 'react'
import { Navigate } from 'react-router-dom'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { MapPin, Plus, Pencil, Trash2, List, LayoutGrid, X, BookOpen, Package, Gem, ShoppingBag, Layers, Tag } from 'lucide-react'
import api from '../api'
import { useAuth } from '../hooks/useAuth'
import { usePersistedView } from '../hooks/usePersistedView'
import ConfirmModal from '../components/ConfirmModal'

const BUILT_IN_TYPES = [
  { kind: 'binder',       label: 'Binder' },
  { kind: 'box',          label: 'Box' },
  { kind: 'display_case', label: 'Display Case' },
  { kind: 'bag',          label: 'Bag' },
  { kind: 'deck',         label: 'Deck' },
]

const NEW_TYPE = 'new-custom-type'

function LocationIcon({ kind, size = 18 }) {
  switch (kind) {
    case 'binder':       return <BookOpen size={size} />
    case 'box':          return <Package size={size} />
    case 'display_case': return <Gem size={size} />
    case 'bag':          return <ShoppingBag size={size} />
    case 'deck':         return <Layers size={size} />
    default:             return <Tag size={size} />
  }
}

function errorDetail(err, fallback) {
  const detail = err?.response?.data?.detail
  return typeof detail === 'string' ? detail : fallback
}

function countsText(location) {
  const cards = `${location.card_count} card${location.card_count === 1 ? '' : 's'}`
  const decks = `${location.deck_count} deck${location.deck_count === 1 ? '' : 's'}`
  return `${cards} · ${decks}`
}

function LocationFormModal({ location, customTypes, onClose }) {
  const qc = useQueryClient()
  const [form, setForm] = useState({
    name: location?.name ?? '',
    type: !location ? 'binder' : location.kind === 'custom' ? `custom:${location.custom_type_id}` : location.kind,
    newTypeName: '',
    notes: location?.notes ?? '',
  })
  const [error, setError] = useState('')

  const save = useMutation({
    mutationFn: async () => {
      let kind = form.type
      let customTypeId = null
      if (form.type === NEW_TYPE) {
        const created = await api.post('/locations/types', { name: form.newTypeName.trim() })
        customTypeId = created.data.id
        kind = 'custom'
        setForm(f => ({ ...f, type: `custom:${customTypeId}`, newTypeName: '' }))
        qc.invalidateQueries({ queryKey: ['location-types'] })
      } else if (form.type.startsWith('custom:')) {
        customTypeId = Number(form.type.slice('custom:'.length))
        kind = 'custom'
      }
      const payload = { name: form.name.trim(), kind, custom_type_id: customTypeId, notes: form.notes }
      return location ? api.patch(`/locations/${location.id}`, payload) : api.post('/locations', payload)
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['locations'] })
      qc.invalidateQueries({ queryKey: ['location-types'] })
      onClose()
    },
    onError: (err) => setError(errorDetail(err, 'Could not save the location.')),
  })

  const canSave = form.name.trim() && (form.type !== NEW_TYPE || form.newTypeName.trim()) && !save.isPending

  return (
    <div className="modal-overlay" onClick={onClose}>
      <div className="modal" onClick={e => e.stopPropagation()}>
        <h2>{location ? 'Edit Location' : 'New Location'}</h2>
        {error && <div className="error">{error}</div>}

        <div className="form-group">
          <label>Name</label>
          <input autoFocus value={form.name} maxLength={100} placeholder="Trade Binder"
            onChange={e => setForm(f => ({ ...f, name: e.target.value }))} />
        </div>

        <div className="form-group">
          <label>Type</label>
          <select value={form.type} onChange={e => setForm(f => ({ ...f, type: e.target.value }))}>
            {BUILT_IN_TYPES.map(t => <option key={t.kind} value={t.kind}>{t.label}</option>)}
            {customTypes.map(t => <option key={t.id} value={`custom:${t.id}`}>{t.name}</option>)}
            <option value={NEW_TYPE}>Custom...</option>
          </select>
        </div>

        {form.type === NEW_TYPE && (
          <div className="form-group">
            <label>Custom Type Name</label>
            <input value={form.newTypeName} maxLength={50} placeholder="Card House"
              onChange={e => setForm(f => ({ ...f, newTypeName: e.target.value }))} />
          </div>
        )}

        <div className="form-group">
          <label>Notes</label>
          <textarea rows={3} value={form.notes} maxLength={2000}
            onChange={e => setForm(f => ({ ...f, notes: e.target.value }))} />
        </div>

        <div className="modal-footer">
          <button className="btn btn-ghost" onClick={onClose}>Cancel</button>
          <button className="btn btn-primary" onClick={() => { setError(''); save.mutate() }} disabled={!canSave}>
            {save.isPending ? 'Saving' : location ? 'Save Changes' : 'Add Location'}
          </button>
        </div>
      </div>
    </div>
  )
}

export default function Locations() {
  useEffect(() => { document.title = 'Locations - OpenMTG' }, [])

  const qc = useQueryClient()
  const { locationsEnabled } = useAuth()
  const [viewMode, setViewMode] = usePersistedView('locations-view', 'grid')
  const [editing, setEditing] = useState(null)
  const [confirmAction, setConfirmAction] = useState(null)
  const [typeError, setTypeError] = useState('')

  const { data: locations = [], isLoading } = useQuery({
    queryKey: ['locations'],
    queryFn: () => api.get('/locations').then(r => r.data),
    enabled: locationsEnabled,
  })

  const { data: customTypes = [] } = useQuery({
    queryKey: ['location-types'],
    queryFn: () => api.get('/locations/types').then(r => r.data),
    enabled: locationsEnabled,
  })

  const remove = useMutation({
    mutationFn: (id) => api.delete(`/locations/${id}`),
    onSuccess: () => {
      for (const key of ['locations', 'location-types', 'collection', 'decks']) {
        qc.invalidateQueries({ queryKey: [key] })
      }
    },
  })

  const removeType = useMutation({
    mutationFn: (id) => api.delete(`/locations/types/${id}`),
    onSuccess: () => { setTypeError(''); qc.invalidateQueries({ queryKey: ['location-types'] }) },
    onError: (err) => setTypeError(errorDetail(err, 'Could not delete the type.')),
  })

  if (!locationsEnabled) return <Navigate to="/collection" replace />

  const confirmDelete = (location) => setConfirmAction({
    message: `Delete "${location.name}"? Its ${countsText(location)} stay in your collection with no location.`,
    onConfirm: () => { remove.mutate(location.id); setConfirmAction(null) },
  })

  const confirmDeleteType = (type) => setConfirmAction({
    message: `Delete the custom type "${type.name}"?`,
    onConfirm: () => { removeType.mutate(type.id); setConfirmAction(null) },
  })

  const actions = (location) => (
    <>
      <button className="btn btn-ghost btn-sm" onClick={() => setEditing(location)} title="Edit">
        <Pencil size={14} />
      </button>
      <button className="btn btn-danger btn-sm" onClick={() => confirmDelete(location)} title="Delete">
        <Trash2 size={14} />
      </button>
    </>
  )

  return (
    <div>
      <div className="page-header">
        <div>
          <h1>Locations</h1>
          <p className="page-subtitle">Where cards and decks are kept.</p>
        </div>
        <div className="flex-gap">
          <div className="btn-group">
            <button
              className={`btn btn-sm ${viewMode === 'list' ? 'btn-primary' : 'btn-ghost'}`}
              onClick={() => setViewMode('list')} title="List view">
              <List size={15} />
            </button>
            <button
              className={`btn btn-sm ${viewMode === 'grid' ? 'btn-primary' : 'btn-ghost'}`}
              onClick={() => setViewMode('grid')} title="Grid view">
              <LayoutGrid size={15} />
            </button>
          </div>
          <button className="btn btn-primary btn-sm" onClick={() => setEditing('new')}>
            <Plus size={16} /> Add New Location
          </button>
        </div>
      </div>

      {customTypes.length > 0 && (
        <div className="location-types-bar">
          <span className="text-muted-sm">Custom types:</span>
          {customTypes.map(t => (
            <span key={t.id} className="location-type-chip">
              {t.name}
              <button className="location-type-chip-remove" title={`Delete the ${t.name} type`}
                onClick={() => confirmDeleteType(t)}>
                <X size={12} />
              </button>
            </span>
          ))}
        </div>
      )}
      {typeError && <div className="error">{typeError}</div>}

      {isLoading && <div className="loading">Loading locations</div>}

      {!isLoading && locations.length === 0 && (
        <div className="empty-state">
          <MapPin size={32} />
          <p>No locations yet.</p>
          <p>Add the binders, boxes, decks and other places you keep your cards.</p>
        </div>
      )}

      {locations.length > 0 && viewMode === 'grid' && (
        <div className="location-grid">
          {locations.map(location => (
            <div key={location.id} className="stat-card location-tile">
              <div className="location-tile-header">
                <LocationIcon kind={location.kind} />
                <div>
                  <div className="location-tile-name">{location.name}</div>
                  <div className="text-muted-xs">{location.type_label}</div>
                </div>
              </div>
              <div className="location-tile-counts">{countsText(location)}</div>
              {location.notes && <div className="location-tile-notes">{location.notes}</div>}
              <div className="location-tile-actions">{actions(location)}</div>
            </div>
          ))}
        </div>
      )}

      {locations.length > 0 && viewMode === 'list' && (
        <table className="table">
          <thead>
            <tr>
              <th>Name</th>
              <th>Type</th>
              <th>Cards</th>
              <th>Decks</th>
              <th>Notes</th>
              <th />
            </tr>
          </thead>
          <tbody>
            {locations.map(location => (
              <tr key={location.id}>
                <td className="collection-card-name">{location.name}</td>
                <td className="text-muted-sm">{location.type_label}</td>
                <td>{location.card_count}</td>
                <td>{location.deck_count}</td>
                <td className="collection-notes-cell">{location.notes}</td>
                <td>
                  <div className="flex-gap" style={{ justifyContent: 'flex-end' }}>{actions(location)}</div>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}

      {editing && (
        <LocationFormModal
          location={editing === 'new' ? null : editing}
          customTypes={customTypes}
          onClose={() => setEditing(null)}
        />
      )}

      {confirmAction && (
        <ConfirmModal
          message={confirmAction.message}
          onConfirm={confirmAction.onConfirm}
          onCancel={() => setConfirmAction(null)}
        />
      )}
    </div>
  )
}
