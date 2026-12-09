import React, { useEffect, useRef, useState } from 'react';
import { createRoot } from 'react-dom/client';
import './style.css';

type Person = { id: number; name: string; preferences: string[]; brands: string[]; notes: string; age: number | null };
type Occasion = { id: number; person_id: number; title: string; date: string | null; budget_cents: number | null; completed: boolean };
type Candidate = { id: number; title: string; url: string; image_url: string | null; price: string | null };
type Gift = { id: number; candidate: Candidate; purchased: boolean };
type SearchResponse = { results: Candidate[]; message: string | null };

async function api<T>(path: string, method = 'GET', body?: object): Promise<T> {
  const response = await fetch('/api' + path, {
    method,
    headers: body ? { 'Content-Type': 'application/json' } : undefined,
    body: body ? JSON.stringify(body) : undefined,
  });
  if (!response.ok) {
    const data = await response.json().catch(() => null);
    throw new Error(typeof data?.detail === 'string' ? data.detail : `Request failed (${response.status}).`);
  }
  return response.json();
}

const items = (value: string) => value.split(',').map(s => s.trim()).filter(Boolean);
const selectedFromUrl = () => {
  const value = new URLSearchParams(window.location.search).get('occasion');
  return value && /^[1-9]\d*$/.test(value) && Number.isSafeInteger(Number(value)) ? Number(value) : null;
};

const eurosIn = (text: string) => {
  const match = text.replace(/\s/g, '').match(/(\d+(?:[.,]\d{1,2})?)/);
  return match ? Number(match[1].replace(',', '.')) : null;
};

const retailerName = (url: string) => { try { return new URL(url).hostname.replace(/^www\./, ''); } catch { return ''; } };

function ProductCard({ product, children }: { product: Candidate; children: React.ReactNode }) {
  const [broken, setBroken] = useState(false);
  return <div className="item product">
    <a className="product-image" href={product.url} target="_blank" rel="noopener noreferrer" aria-label={`View ${product.title}`} tabIndex={-1}>
      {product.image_url && !broken
        ? <img src={product.image_url} alt="" loading="lazy" referrerPolicy="no-referrer" onError={() => setBroken(true)} />
        : <span aria-hidden="true">✧</span>}
    </a>
    <div className="product-info">
      <a href={product.url} target="_blank" rel="noopener noreferrer">{product.title}</a>
      <span className="product-meta">{product.price && <b>{product.price}</b>}<span>{retailerName(product.url)}</span></span>
      <small>Price as listed when found; stock and delivery unverified</small>
    </div>
    <div className="product-actions">{children}</div>
  </div>;
}

function App() {
  const page = window.location.pathname === '/occasions' ? 'occasions' : 'people';
  const [people, setPeople] = useState<Person[]>([]);
  const [occasions, setOccasions] = useState<Occasion[]>([]);
  const [selected, setSelected] = useState<number | null>(selectedFromUrl);
  const [gifts, setGifts] = useState<Gift[]>([]);
  const [results, setResults] = useState<Candidate[]>([]);
  const [message, setMessage] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [focus, setFocus] = useState('');
  const [linkUrl, setLinkUrl] = useState('');
  const [draft, setDraft] = useState<{ found: boolean; url: string; title: string; price: string; image_url: string } | null>(null);
  const [editing, setEditing] = useState<number | null>(null);
  const [name, setName] = useState('');
  const [preferences, setPreferences] = useState('');
  const [brands, setBrands] = useState('');
  const [notes, setNotes] = useState('');
  const [age, setAge] = useState('');
  const [personId, setPersonId] = useState('');
  const [title, setTitle] = useState('');
  const [date, setDate] = useState('');
  const [budget, setBudget] = useState('');
  const nameInput = useRef<HTMLInputElement>(null);
  const selectedRef = useRef(selected);

  const occasion = occasions.find(o => o.id === selected);
  const person = people.find(p => p.id === occasion?.person_id);
  const refresh = async () => {
    const [p, o] = await Promise.all([api<Person[]>('/people'), api<Occasion[]>('/occasions')]);
    setPeople(p); setOccasions(o);
  };
  const loadGifts = async (id: number) => {
    const loaded = await api<Gift[]>(`/occasions/${id}/gifts`);
    if (selectedRef.current === id) setGifts(loaded);
  };
  useEffect(() => { refresh().catch(e => setError(e.message)); }, []);
  useEffect(() => {
    const onPopState = () => {
      const id = selectedFromUrl();
      selectedRef.current = id;
      setSelected(id);
    };
    window.addEventListener('popstate', onPopState);
    return () => window.removeEventListener('popstate', onPopState);
  }, []);
  useEffect(() => {
    setResults([]); setMessage(''); setLinkUrl(''); setDraft(null); setFocus(''); setGifts([]);
    if (page === 'occasions' && selected !== null) loadGifts(selected).catch(e => setError(e.message));
  }, [selected, page]);

  function chooseOccasion(id: number) {
    window.history.pushState(null, '', `/occasions?occasion=${id}`);
    selectedRef.current = id;
    setSelected(id);
  }
  async function run(action: () => Promise<void>) {
    setError(''); setBusy(true);
    try { await action(); } catch (e) { setError(e instanceof Error ? e.message : 'Unexpected error.'); }
    finally { setBusy(false); }
  }
  function resetPerson() { setEditing(null); setName(''); setPreferences(''); setBrands(''); setNotes(''); setAge(''); }
  function editPerson(p: Person) {
    setEditing(p.id); setName(p.name); setPreferences(p.preferences.join(', '));
    setBrands(p.brands.join(', ')); setNotes(p.notes); setAge(p.age === null ? '' : String(p.age));
    nameInput.current?.focus();
  }

  return <div className="app-shell">
    <header className="site-header">
      <div className="topbar">
        <a className="brand" href="/people"><span className="brand-mark" aria-hidden="true">✳</span><span>Wise Gesture<small>THE THOUGHTFUL GIFT PLANNER</small></span></a>
        <nav className="navigation" aria-label="Main navigation">
          <a href="/people" aria-current={page === 'people' ? 'page' : undefined}><span aria-hidden="true">♡</span> People</a>
          <a href="/occasions" aria-current={page === 'occasions' ? 'page' : undefined}><span aria-hidden="true">✧</span> Occasions</a>
        </nav>
        <span className="topbar-note"><span className="status-dot" /> YOUR THOUGHTFUL SPACE</span>
      </div>
    </header>
    <main>
      <div className={`page-intro ${page}`}>
        <div className="intro-copy"><span className="eyebrow hero-eyebrow"><span aria-hidden="true">✦</span> {page === 'people' ? 'IT STARTS WITH THEM' : 'A LITTLE MORE THOUGHTFUL'}</span>
          <h1>{page === 'people' ? <>The people <em>you love.</em></> : <>Make the moment <em>matter.</em></>}</h1>
          <p>{page === 'people' ? 'Keep the little details close, so every gift feels personal.' : 'From the first idea to the final gift, plan it all in one place.'}</p>
        </div>
        <div className="intro-art" aria-hidden="true"><div className="art-orbit orbit-one" /><div className="art-orbit orbit-two" /><span>{page === 'people' ? '♡' : '✧'}</span><i className="art-sparkle">✦</i><i className="art-dot" /></div>
        <div className="intro-stat"><strong>{page === 'people' ? people.length : occasions.length}</strong><span>{page === 'people' ? 'PEOPLE TO CELEBRATE' : 'OCCASIONS PLANNED'}</span></div>
      </div>
      {error && <div className="alert" role="alert">{error}</div>}
      {page === 'people' ? <div className="people-layout">
        <section className="panel directory-panel">
          <div className="panel-heading"><div><span className="eyebrow">YOUR LITTLE BLACK BOOK</span><h2>People</h2><p className="muted">The details that make a gift feel like them.</p></div><span className="count-badge">{people.length} {people.length === 1 ? 'person' : 'people'}</span></div>
          {!people.length && <div className="empty directory-empty"><span className="empty-icon" aria-hidden="true">♡</span><div><strong>Start with someone special.</strong><p>Add a person and remember what makes them, them.</p></div></div>}
          <div className="person-list">{people.map(p => <div className="person" key={p.id}><span className="avatar" aria-hidden="true">{Array.from(p.name)[0]?.toUpperCase()}</span>
            <div className="person-copy"><strong>{p.name}</strong><small>{[p.age !== null ? `${p.age} years` : '', ...p.preferences, ...p.brands].filter(Boolean).join(' · ') || 'No preferences yet'}</small></div>
            <button className="text-button" disabled={busy} aria-label={`Edit ${p.name}`} onClick={() => editPerson(p)}>Edit <span aria-hidden="true">↗</span></button></div>)}</div>
          <div className="panel-footnote"><span aria-hidden="true">✳</span> Thoughtful gifts begin with the details.</div>
        </section>
        <section className="panel form-panel">
          <div className="panel-heading"><div><span className="eyebrow">{editing ? 'MAKE A CHANGE' : 'SOMEONE SPECIAL'}</span><h2>{editing ? 'Edit person' : 'Add a person'}</h2><p className="muted">Save what they love for later.</p></div><span className="section-icon" aria-hidden="true">＋</span></div>
          <form onSubmit={e => { e.preventDefault(); void run(async () => {
            const years = age.trim() === '' ? null : Number(age);
            if (years !== null && (!Number.isInteger(years) || years < 0 || years > 120)) throw new Error('Enter an age between 0 and 120.');
            await api(`/people${editing ? `/${editing}` : ''}`, editing ? 'PUT' : 'POST',
              { name, preferences: items(preferences), brands: items(brands), notes, age: years });
            resetPerson(); await refresh();
          }); }}>
            <label>Name<input ref={nameInput} required maxLength={120} value={name} onChange={e => setName(e.target.value)} placeholder="Their name" /></label>
            <label>Age <small>optional, helps tailor ideas to their stage of life</small><input type="number" min="0" max="120" step="1" value={age} onChange={e => setAge(e.target.value)} placeholder="e.g. 34" /></label>
            <label>Likes <small>comma separated</small><input value={preferences} onChange={e => setPreferences(e.target.value)} placeholder="Coffee, hiking, photography" /></label>
            <label>Brands <small>comma separated</small><input value={brands} onChange={e => setBrands(e.target.value)} placeholder="Favorite brands" /></label>
            <label>Private notes <small>not sent to providers</small><textarea maxLength={5000} value={notes} onChange={e => setNotes(e.target.value)} placeholder="Anything you’d like to remember" /></label>
            <div className="actions"><button disabled={busy}>{editing ? 'Save changes' : 'Add person'} <span aria-hidden="true">↗</span></button>{editing && <button type="button" className="subtle" onClick={resetPerson}>Cancel</button>}</div>
          </form>
        </section>
      </div> : <div className="occasion-layout">
        <div className="occasion-sidebar">
          <section className="panel occasion-panel">
            <div className="panel-heading"><div><span className="eyebrow">MOMENTS TO REMEMBER</span><h2>Occasions</h2><p className="muted">Select an occasion to plan its gifts.</p></div><span className="section-icon warm" aria-hidden="true">✧</span></div>
            {!occasions.length && <div className="empty compact-empty"><span aria-hidden="true">✧</span><div><strong>No occasions yet.</strong><p>Create one below to get started.</p></div></div>}
            <div className="occasion-list">{occasions.map(o => <button key={o.id} disabled={busy} aria-pressed={selected === o.id} className={`occasion ${selected === o.id ? 'active' : ''}`} onClick={() => chooseOccasion(o.id)}>
              <span className="occasion-icon" aria-hidden="true">✦</span><span className="occasion-copy"><strong>{o.title}</strong><span>{people.find(p => p.id === o.person_id)?.name} {o.completed ? '· Completed' : ''}</span></span><span className="occasion-arrow" aria-hidden="true">↗</span>
            </button>)}</div>
            <form onSubmit={e => { e.preventDefault(); void run(async () => {
              const cents = budget === '' ? null : Math.round(Number(budget) * 100);
              if (cents !== null && (!Number.isFinite(cents) || cents < 0)) throw new Error('Enter a valid budget.');
              const created = await api<Occasion>('/occasions', 'POST', { person_id: Number(personId), title, date: date || null, budget_cents: cents });
              setTitle(''); setDate(''); setBudget(''); await refresh(); chooseOccasion(created.id);
            }); }}>
              <div className="form-heading"><div><h3>New occasion</h3><p className="muted">Give your plans a place to live.</p></div><span aria-hidden="true">＋</span></div>
              <label>Person<select required value={personId} onChange={e => setPersonId(e.target.value)}><option value="">Choose a person</option>{people.map(p => <option value={p.id} key={p.id}>{p.name}</option>)}</select></label>
              {!people.length && <p className="field-note">First, <a href="/people">add a person</a> to plan for.</p>}
              <label>Occasion<input required maxLength={120} value={title} onChange={e => setTitle(e.target.value)} placeholder="Birthday" /></label>
              <div className="form-grid"><label>Date <small>optional</small><input type="date" value={date} onChange={e => setDate(e.target.value)} /></label>
              <label>Budget (€) <small>optional</small><input type="number" min="0" step="0.01" value={budget} onChange={e => setBudget(e.target.value)} /></label></div>
              <button disabled={busy || !people.length}>Create occasion <span aria-hidden="true">↗</span></button>
            </form>
          </section>
        </div>
        {occasion ? <section className="panel planning-panel">
          <div className="section-head"><div><span className="eyebrow">{occasion.completed ? '✓ COMPLETED' : '✦ GIFT PLANNING'}</span><h2>{occasion.title} for {person?.name}</h2>
            <p className="muted">{occasion.date || 'No date'}{occasion.budget_cents !== null && ` · Budget €${(occasion.budget_cents / 100).toFixed(2)}`}</p></div>
            {!occasion.completed && <button className="subtle" disabled={busy} onClick={() => void run(async () => { await api(`/occasions/${occasion.id}/complete`, 'POST'); if (selectedRef.current === occasion.id) setResults([]); await refresh(); })}>Complete occasion</button>}
          </div>
          <div className="list-heading"><h3>Occasion gift list</h3><span className="count-badge">{gifts.length} saved</span></div>
          <p className="muted">Only suggestions you explicitly add appear here.</p>
          {!gifts.length && <div className="empty"><span aria-hidden="true">✧</span><div><strong>A little space for big ideas.</strong><p>Your saved gifts will appear here.</p></div></div>}
          {gifts.map(g => <ProductCard key={g.id} product={g.candidate}>
            <label className="check"><input type="checkbox" checked={g.purchased} disabled={busy || occasion.completed} onChange={e => void run(async () => { await api(`/occasions/${occasion.id}/gifts/${g.id}`, 'PATCH', { purchased: e.target.checked }); await loadGifts(occasion.id); })} /> Purchased</label>
            <button className="subtle" disabled={busy || occasion.completed} onClick={() => { if (window.confirm('Remove this gift from the list?')) void run(async () => { await api(`/occasions/${occasion.id}/gifts/${g.id}`, 'DELETE'); await loadGifts(occasion.id); }); }}>Remove</button></ProductCard>)}
          {!occasion.completed && <>
            <div className="discovery link-add"><div className="discovery-title"><span className="discovery-icon" aria-hidden="true">＋</span><div><span className="eyebrow">FOUND IT YOURSELF?</span><h3>Add a product by link</h3></div></div>
              <p className="muted">Paste a product link from one of your retailers or from Amazon (Amazon prices usually need to be typed in). We read the name, image and price when the shop allows it; otherwise fill them in.</p>
              <form className="link-form" onSubmit={e => { e.preventDefault(); void run(async () => {
                const preview = await api<{ found: boolean; url: string; title: string | null; price: string | null; image_url: string | null }>('/product-preview', 'POST', { url: linkUrl.trim() });
                setDraft({ found: preview.found, url: preview.url, title: preview.title || '', price: preview.price || '', image_url: preview.image_url || '' });
              }); }}>
                <input type="url" required placeholder="https://…" value={linkUrl} disabled={busy} onChange={e => { setLinkUrl(e.target.value); setDraft(null); }} aria-label="Product link" />
                <button className="subtle" disabled={busy || !linkUrl.trim()}>Preview</button>
              </form>
              {draft && <form className="link-draft" onSubmit={e => { e.preventDefault(); void run(async () => {
                await api(`/occasions/${occasion.id}/gifts/from-url`, 'POST', { url: draft.url, title: draft.title, price: draft.price || null, image_url: draft.image_url || null });
                setLinkUrl(''); setDraft(null); await loadGifts(occasion.id);
              }); }}>
                {!draft.found && <p className="notice">This shop did not share the product details. Fill them in to add it.</p>}
                {draft.found && <ProductCard product={{ id: 0, title: draft.title, url: draft.url, image_url: draft.image_url || null, price: draft.price || null }}><span /></ProductCard>}
                <label>Name<input required maxLength={300} value={draft.title} onChange={e => setDraft({ ...draft, title: e.target.value })} /></label>
                <label>Price (€)<input maxLength={40} inputMode="decimal" value={draft.price} onChange={e => setDraft({ ...draft, price: e.target.value })} placeholder="e.g. 39,90" /></label>
                <label>Image link <small>optional</small><input type="url" maxLength={2048} value={draft.image_url} onChange={e => setDraft({ ...draft, image_url: e.target.value })} placeholder="https://…" /></label>
                {occasion.budget_cents !== null && eurosIn(draft.price) !== null && eurosIn(draft.price)! * 100 > occasion.budget_cents && <p className="notice" role="status">This is over the €{(occasion.budget_cents / 100).toFixed(2)} budget.</p>}
                <button disabled={busy || !draft.title.trim()}>Add to gift list</button>
              </form>}
            </div>
            <div className="discovery"><div className="discovery-title"><span className="discovery-icon" aria-hidden="true">✦</span><div><span className="eyebrow">A LITTLE HELP FINDING IT</span><h3>Find suggestions</h3></div></div>
              <p className="muted">Specific products sourced through Brave from Portuguese retailers and selected with OpenAI, tailored to their likes, brands and age. Verify details, price, availability and delivery with the retailer.</p>
              <label>Looking for something specific? <small>optional, replaces their likes and brands for this search</small><textarea rows={2} maxLength={200} value={focus} disabled={busy} onChange={e => setFocus(e.target.value)} placeholder='e.g. a warm winter jacket, or something for running' /></label>
              <button disabled={busy} onClick={() => void run(async () => {
                const response = await api<SearchResponse>(`/occasions/${occasion.id}/search`, 'POST', { include_amazon: false, focus: focus.trim() || null });
                if (selectedRef.current === occasion.id) { setResults(response.results); setMessage(response.message || ''); }
              })}>{busy ? 'Working…' : results.length ? 'Find more suggestions' : 'Find 10 suggestions'} <span aria-hidden="true">↗</span></button>
            </div>
            {message && <p className="notice" role="status">{message}</p>}
            {results.length > 0 && <div className="results-heading"><h3>Search suggestions</h3><p className="muted">These are not saved until you add them.</p></div>}
            {results.map(r => <ProductCard key={r.id} product={r}>
              <button className="subtle" disabled={busy || gifts.some(g => g.candidate.id === r.id)} onClick={() => void run(async () => { await api(`/occasions/${occasion.id}/gifts`, 'POST', { candidate_id: r.id }); await loadGifts(occasion.id); })}>{gifts.some(g => g.candidate.id === r.id) ? 'Added' : 'Add to gift list'}</button></ProductCard>)}
          </>}
        </section> : <section className="panel planning-empty"><span className="planning-empty-icon" aria-hidden="true">✧</span><span className="eyebrow">A LITTLE SOMETHING SPECIAL</span><h2>Your next great gift<br /><em>starts here.</em></h2><p>Choose an occasion or create a new one to find ideas and keep track of the gifts you love.</p><div className="empty-steps"><span><b>01</b> Pick an occasion</span><span><b>02</b> Discover ideas</span><span><b>03</b> Save your favorites</span></div></section>}
      </div>}
      <footer><span className="brand-mark footer-mark" aria-hidden="true">✳</span><span>Thoughtful gifts, chosen by you.</span><span>No purchases are made here.</span></footer>
    </main>
  </div>;
}

createRoot(document.getElementById('root')!).render(<React.StrictMode><App /></React.StrictMode>);
