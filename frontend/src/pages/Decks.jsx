import { useState, useEffect } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { useAuth } from '../hooks/useAuth'
import { Plus, Upload, Trash2, ChevronRight, Eye } from 'lucide-react'
import ConfirmModal from '../components/ConfirmModal'
import { DeckPreviewRow } from '../components/DeckPreviewRow'
import DeckImportModal from '../components/DeckImportModal'
import LocationSelect from '../components/LocationSelect'
import { useLocations, locationNameMap } from '../hooks/useLocations'
import api from '../api'

const DECK_CARD_W = 60

export default function Decks() {
  useEffect(() => { document.title = 'Decks - OpenMTG' }, [])

  const qc = useQueryClient()
  const { showroomEnabled } = useAuth()
  const { locations } = useLocations()
  const locationNames = locationNameMap(locations)
  const [showCreate, setShowCreate] = useState(false)
  const [showImport, setShowImport] = useState(false)
  const [form, setForm] = useState({ name: '', format: '', description: '', location_id: null })
  const [confirmAction, setConfirmAction] = useState(null)

  const { data: decks = [], loading } = useQuery({
    queryKey: ['decks'],
    queryFn: () => api.get('/decks').then(r => r.data),
  })

  const create = useMutation({
    mutationFn: () => api.post('/decks', form),
    onSuccess: () => {
      qc.invalidateQueries(['decks'])
      setShowCreate(false)
      setForm({ name: '', format: '', description: '', location_id: null })
    }
  })

  const remove = useMutation({
    mutationFn: (id) => api.delete(`/decks/${id}`),
    onSuccess: () => qc.invalidateQueries(['decks']),
  })

  const togglePublic = useMutation({
    mutationFn: (deck) => api.patch(`/decks/${deck.id}`, { is_public: !deck.is_public }),
    onSuccess: () => qc.invalidateQueries(['decks']),
  })

  const FORMATS = ['Standard', 'Pioneer', 'Modern', 'Legacy', 'Vintage', 'Commander', 'Pauper', 'Draft', 'Other']

  return (
    <div>
      <div className="page-header">
        <h1>Decks</h1>
        <div className="flex-gap">
          <button className="btn btn-ghost btn-sm" onClick={() => setShowImport(true)}>
            <Upload size={16} /> Import
          </button>
          <button className="btn btn-primary btn-sm" onClick={() => setShowCreate(true)}>
            <Plus size={16} /> New Deck
          </button>
        </div>
      </div>

      {loading && <div className="loading">Loading decks</div>}

      {!loading && decks.length === 0 && (
        <div className="empty-state">
          <p>No decks.</p>
        </div>
      )}

      <div className="deck-list">
        {decks.map(deck => (
          <DeckPreviewRow
            key={deck.id}
            deck={deck}
            cardW={DECK_CARD_W}
            location={locationNames[deck.location_id]}
            actions={
              <>
                {showroomEnabled && (
                  <button
                    className="btn btn-ghost btn-sm"
                    title={deck.is_public ? 'Remove from showroom' : 'Add to showroom'}
                    style={{ color: deck.is_public ? 'var(--accent)' : undefined }}
                    onClick={() => togglePublic.mutate(deck)}>
                    <Eye size={14} />
                  </button>
                )}
                <button
                  className="btn btn-danger btn-sm"
                  onClick={() => setConfirmAction({
                    message: 'Delete this deck?',
                    onConfirm: () => { remove.mutate(deck.id); setConfirmAction(null) }
                  })}>
                  <Trash2 size={14} />
                </button>
                <Link to={`/decks/${deck.id}`} className="btn btn-ghost btn-sm">
                  Open <ChevronRight size={14} />
                </Link>
              </>
            }
          />
        ))}
      </div>

      {showCreate && (
        <div className="modal-overlay" onClick={() => setShowCreate(false)}>
          <div className="modal" onClick={e => e.stopPropagation()}>
            <h2>New Deck</h2>
            <div className="form-group">
              <label>Name</label>
              <input autoFocus value={form.name}
                onChange={e => setForm(f => ({ ...f, name: e.target.value }))} />
            </div>
            <div className="form-group">
              <label>Format</label>
              <select value={form.format}
                onChange={e => setForm(f => ({ ...f, format: e.target.value }))}>
                <option value="">Select format</option>
                {FORMATS.map(f => <option key={f} value={f}>{f}</option>)}
              </select>
            </div>
            <div className="form-group">
              <label>Description</label>
              <textarea rows={2} value={form.description}
                onChange={e => setForm(f => ({ ...f, description: e.target.value }))} />
            </div>
            <LocationSelect value={form.location_id}
              onChange={id => setForm(f => ({ ...f, location_id: id }))} />
            <div className="modal-footer">
              <button className="btn btn-ghost" onClick={() => setShowCreate(false)}>Cancel</button>
              <button className="btn btn-primary" onClick={() => create.mutate()}
                disabled={!form.name || create.isPending}>
                {create.isPending ? 'Creating' : 'Create Deck'}
              </button>
            </div>
          </div>
        </div>
      )}

      {confirmAction && (
        <ConfirmModal
          message={confirmAction.message}
          onConfirm={confirmAction.onConfirm}
          onCancel={() => setConfirmAction(null)}
        />
      )}

      {showImport && (
        <DeckImportModal
          onClose={() => setShowImport(false)}
          onImported={() => qc.invalidateQueries(['decks'])}
        />
      )}
    </div>
  )
}
