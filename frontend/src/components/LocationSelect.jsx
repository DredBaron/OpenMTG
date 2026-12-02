import { useLocations } from '../hooks/useLocations'

export default function LocationSelect({ value, onChange, label = 'Location', style }) {
  const { enabled, locations } = useLocations()
  if (!enabled) return null

  return (
    <div className="form-group" style={style}>
      <label>{label}</label>
      <select value={value ?? ''}
        onChange={e => onChange(e.target.value === '' ? null : Number(e.target.value))}>
        <option value="">No location</option>
        {locations.map(l => (
          <option key={l.id} value={l.id}>{l.name} ({l.type_label})</option>
        ))}
      </select>
    </div>
  )
}
