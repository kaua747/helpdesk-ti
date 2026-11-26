// Tela do HelpDesk. Todo texto vindo da API passa por esc() antes de ir para o HTML,
// para impedir que um título como <script> seja executado (XSS).
"use strict";
const API = "";  // em microsserviços, continua vazio: a tela é servida pelo gateway
const $ = (id) => document.getElementById(id);
const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const fmt = (s) => new Date(s).toLocaleString("pt-BR", { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" });
const ROTULO = { aberto: "aberto", em_atendimento: "em atendimento", resolvido: "resolvido", fechado: "fechado" };

document.querySelectorAll('input[type="password"]').forEach((campo) => {
  const grupo = document.createElement("div"); grupo.className = "campo-senha";
  campo.parentNode.insertBefore(grupo, campo); grupo.appendChild(campo);
  const botao = document.createElement("button");
  botao.type = "button"; botao.className = "mostrar-senha";
  botao.innerHTML = '<svg class="icone-olho" viewBox="0 0 24 24" aria-hidden="true"><path d="M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7S2 12 2 12Z"/><circle cx="12" cy="12" r="3"/><path class="risco-olho" d="m4 4 16 16"/></svg>';
  botao.setAttribute("aria-label", `Mostrar ${campo.labels?.[0]?.textContent || "senha"}`);
  botao.setAttribute("aria-pressed", "false");
  botao.addEventListener("click", () => {
    const visivel = campo.type === "password";
    campo.type = visivel ? "text" : "password";
    botao.setAttribute("aria-pressed", String(visivel));
    botao.setAttribute("aria-label", `${visivel ? "Ocultar" : "Mostrar"} ${campo.labels?.[0]?.textContent || "senha"}`);
    campo.focus();
  });
  grupo.appendChild(botao);
});

let token = null, eu = null, usuarios = [], ativosCache = [];
const GUIAS = {
  internet: { titulo: "Computador sem internet", passos: ["Confirme se o Wi-Fi está ligado ou o cabo de rede conectado.", "Teste outro site ou sistema para confirmar se a falha é geral.", "Desconecte e reconecte ao Wi-Fi; anote a mensagem de erro.", "Verifique se outras pessoas do setor também estão sem conexão."] },
  computador: { titulo: "Computador não liga ou está lento", passos: ["Confira a alimentação, o cabo e a tomada.", "Anote luzes, bipes ou mensagens que aparecem ao ligar.", "Se estiver lento, feche aplicativos que não está usando.", "Informe quando o problema começou e se ocorre sempre."] },
  impressora: { titulo: "Impressora não imprime", passos: ["Confira se está ligada e sem alerta de papel ou toner.", "Verifique se o computador selecionou a impressora correta.", "Confirme se computador e impressora estão na mesma rede.", "Anote a mensagem exibida e se há trabalhos presos na fila."] },
  acesso: { titulo: "Falha de acesso a sistema ou e-mail", passos: ["Confira se digitou o endereço de e-mail e usuário corretos.", "Anote a mensagem de erro sem compartilhar sua senha.", "Verifique se outros sites e sistemas abrem normalmente.", "Informe qual sistema, horário e atividade estava tentando realizar."] },
};
const DUVIDAS = [
  { titulo: "Estou sem internet", tags: "internet wifi wi-fi rede cabo", passos: ["Confira se o Wi-Fi está ligado ou o cabo conectado.", "Veja se outros dispositivos ou colegas também estão sem conexão.", "Desative e reative o Wi-Fi; se usar cabo, reconecte-o com cuidado.", "Anote a mensagem exibida e os sistemas que não abrem."], cuidado: "Se a falha afetar várias pessoas, informe isso no chamado para a equipe verificar a rede." },
  { titulo: "Apareceu uma tela azul", tags: "tela azul windows reiniciou erro blue screen", passos: ["Anote ou fotografe o código exibido, como INACCESSIBLE_BOOT_DEVICE.", "Se o computador reiniciar, aguarde e veja se o Windows inicia normalmente.", "Desconecte dispositivos USB recém-conectados, se for seguro fazê-lo.", "Informe se aconteceu após atualização, instalação ou queda de energia."], cuidado: "Se a tela azul se repetir ou houver arquivos importantes em risco, pare de tentar corrigir e acione o suporte. Não abra o computador nem reinstale o Windows." },
  { titulo: "Não consigo entrar no e-mail ou sistema", tags: "senha login acesso conta bloqueada", passos: ["Confira se o endereço e o usuário estão corretos.", "Anote a mensagem de erro e o horário da tentativa.", "Verifique se a conexão com a internet está funcionando.", "Use apenas o processo oficial de recuperação de senha da empresa."], cuidado: "Nunca envie sua senha, código de autenticação ou token pelo chamado." },
  { titulo: "Impressora não imprime", tags: "impressora papel fila toner", passos: ["Confira se a impressora está ligada e mostra papel ou toner.", "Verifique se selecionou a impressora correta.", "Confira se há mensagem de erro no computador ou no painel.", "Informe se o problema ocorre com todos ou apenas um documento."], cuidado: "Não force peças ou remova componentes. Peça ajuda se houver papel preso difícil de retirar." },
  { titulo: "Computador está muito lento", tags: "computador lento travando desempenho", passos: ["Anote quando a lentidão começou e quais programas estavam abertos.", "Feche aplicativos que não está usando e aguarde um pouco.", "Confira se há uma mensagem de atualização ou pouco espaço exibida.", "Informe se o problema acontece sempre ou em uma atividade específica."], cuidado: "Não instale programas de limpeza nem apague arquivos corporativos para tentar liberar espaço." },
  { titulo: "Câmera ou microfone não funciona", tags: "camera microfone reunião teams video", passos: ["Confira se a câmera ou o microfone não estão desativados no aplicativo.", "Verifique se o aplicativo selecionou o dispositivo correto.", "Confira as permissões de câmera e microfone nas configurações da empresa.", "Teste em outra reunião ou aplicativo autorizado, se disponível."], cuidado: "Não altere políticas de segurança do computador; informe o nome do aplicativo e o dispositivo usado." },
];
try { token = sessionStorage.getItem("token"); } catch (e) { token = null; }

async function req(metodo, caminho, corpo) {
  const cab = { "Content-Type": "application/json" };
  if (token) cab.Authorization = "Bearer " + token;
  const r = await fetch(API + caminho, { method: metodo, headers: cab, body: corpo ? JSON.stringify(corpo) : undefined });
  const dados = await r.json().catch(() => ({}));
  if (r.status === 401 && caminho !== "/auth/login") { sair(); throw new Error("Sessão expirada. Entre novamente."); }
  if (!r.ok) throw new Error(typeof dados.detail === "string" ? dados.detail : "Dados inválidos (" + r.status + ").");
  return dados;
}

function guardarToken(t) { token = t; try { t ? sessionStorage.setItem("token", t) : sessionStorage.removeItem("token"); } catch (e) {} }
function sair() { guardarToken(null); eu = null; mostrar(false); }
function mostrar(logado) {
  $("tela-login").hidden = logado; $("tela-sistema").hidden = !logado; $("barra").hidden = !logado;
}
function ajustarAcesso() {
  $("novo-ativo").hidden = !equipe();
}
const nome = (id) => (usuarios.find((u) => u.id === id) || {}).nome || "—";
const equipe = () => eu && (eu.perfil === "tecnico" || eu.perfil === "admin");

async function carregar() {
  $("erro").textContent = "";
  eu = await req("GET", "/auth/eu");
  $("quem").textContent = eu.nome + " (" + eu.perfil + ")";
  // Cada parte da tela carrega separada: se um serviço cair, o resto continua aparecendo
  const avisosDeFalha = [];
  const tentar = (caminho, padrao) => req("GET", caminho).catch((e) => { avisosDeFalha.push(e.message); return padrao; });
  const [lista, ativos, chamados, painel, avisos] = await Promise.all([
    tentar("/usuarios", []), tentar("/ativos", []), tentar("/chamados", []),
    tentar("/chamados/painel", { total: 0, por_status: {}, atrasados: 0 }), tentar("/notificacoes", []),
  ]);
  usuarios = lista;
  ativosCache = ativos;
  const ps = painel.por_status;
  $("kpis").innerHTML = [["Total", painel.total], ["Abertos", ps.aberto || 0], ["Em atendimento", ps.em_atendimento || 0],
    ["Resolvidos", (ps.resolvido || 0) + (ps.fechado || 0)], ["Atrasados", painel.atrasados]]
    .map(([t, v]) => `<div class="kpi"><small>${esc(t)}</small><b>${esc(v)}</b></div>`).join("");
  const tecnicos = usuarios.filter((u) => u.perfil === "tecnico");
  $("lista").innerHTML = chamados.map((c) => `<tr>
    <td>${esc(c.id)}</td><td><b>${esc(c.titulo)}</b><br><small>${esc(nome(c.solicitante_id))}</small></td>
    <td class="p-${esc(c.prioridade)}">${esc(c.prioridade)}</td>
    <td><span class="pill s-${esc(c.status)}">${esc(ROTULO[c.status])}</span></td>
    <td>${c.tecnico_id ? esc(nome(c.tecnico_id)) : "—"}</td><td>${esc(fmt(c.prazo_sla))}</td>
    <td><div class="acoes">${acoes(c, tecnicos)}</div></td></tr>`).join("") || `<tr><td colspan="7"><small>Nenhum chamado.</small></td></tr>`;
  $("avisos").innerHTML = avisos.slice().reverse().slice(0, 6).map((a) =>
    `<div class="aviso"><b>${esc(a.tipo)}</b><br>${esc(a.mensagem)}<small>${esc(fmt(a.criada_em))}</small></div>`).join("") || "<small>Nenhuma notificação.</small>";
  $("erro").textContent = [...new Set(avisosDeFalha)].join(" ");
  $("ativo").innerHTML = `<option value="">Nenhum</option>` + ativos.map((a) => `<option value="${esc(a.id)}">${esc(a.patrimonio)} · ${esc(a.descricao)}</option>`).join("");
}

function acoes(c, tecnicos) {
  const botao = (acao, texto, extra = "") => `<button type="button" data-acao="${acao}" data-id="${esc(c.id)}" ${extra}>${esc(texto)}</button>`;
  if (equipe() && c.status === "aberto") {
    const atender = eu.perfil === "tecnico" ? botao("atender", "Atender") : "";
    const atribuir = eu.perfil === "admin" ? `<select id="t${esc(c.id)}" aria-label="Técnico">${tecnicos.map((t) => `<option value="${esc(t.id)}">${esc(t.nome)}</option>`).join("")}</select>` + botao("atribuir", "Atribuir") : "";
    return atender + atribuir;
  }
  if (equipe() && c.status === "em_atendimento") return botao("resolvido", "Resolver");
  if (c.status === "resolvido" && (equipe() || c.solicitante_id === eu.id))
    return botao("fechado", "Fechar") + botao("em_atendimento", "Reabrir", 'class="sec"');
  return "";
}

async function acao(f) { try { await f(); await carregar(); } catch (e) { $("erro").textContent = e.message; } }

$("lista").addEventListener("click", (e) => {
  const b = e.target.closest("button[data-acao]");
  if (!b) return;
  const id = Number(b.dataset.id);
  if (b.dataset.acao === "atribuir") acao(() => req("PATCH", `/chamados/${id}/atribuir`, { tecnico_id: Number($("t" + id).value) }));
  else if (b.dataset.acao === "atender") acao(() => req("PATCH", `/chamados/${id}/atribuir`, { tecnico_id: eu.id }));
  else acao(() => req("PATCH", `/chamados/${id}/status`, { status: b.dataset.acao }));
});

$("novo").addEventListener("submit", (e) => {
  e.preventDefault();
  acao(() => req("POST", "/chamados", {
    titulo: $("titulo").value, descricao: $("descricao").value, prioridade: $("prioridade").value,
    ativo_id: $("ativo").value ? Number($("ativo").value) : null,
  }));
});

function renderAtivos() {
  const termo = $("busca-ativo").value.trim().toLocaleLowerCase("pt-BR");
  const filtrados = ativosCache.filter((a) => [a.patrimonio, a.tipo, a.descricao, a.setor].some((v) => String(v).toLocaleLowerCase("pt-BR").includes(termo)));
  $("lista-ativos").innerHTML = filtrados.map((a) => `<tr><td>${esc(a.patrimonio)}</td><td>${esc(a.tipo)}</td><td>${esc(a.descricao)}</td><td>${esc(a.setor)}</td><td><button type="button" data-abrir-ativo="${esc(a.id)}">Abrir chamado</button></td></tr>`).join("") || `<tr><td colspan="5"><small>Nenhum equipamento encontrado.</small></td></tr>`;
}

document.querySelectorAll(".aba").forEach((aba) => aba.addEventListener("click", () => {
  document.querySelectorAll(".aba").forEach((a) => a.classList.toggle("ativa", a === aba));
  ["chamados", "inventario", "guias", "duvidas"].forEach((id) => $("painel-" + id).hidden = id !== aba.dataset.painel);
  if (aba.dataset.painel === "inventario") renderAtivos();
}));
$("busca-ativo").addEventListener("input", renderAtivos);
$("lista-ativos").addEventListener("click", (e) => {
  const b = e.target.closest("button[data-abrir-ativo]"); if (!b) return;
  const ativo = ativosCache.find((a) => a.id === Number(b.dataset.abrirAtivo));
  if (ativo) {
    $("ativo").value = String(ativo.id);
    $("titulo").value = `Problema com ${ativo.descricao} (${ativo.patrimonio})`;
    $("origem-guia").hidden = true;
    $("novo").scrollIntoView({ behavior: "smooth", block: "center" }); $("descricao").focus();
  }
});
$("novo-ativo").addEventListener("submit", async (e) => {
  e.preventDefault(); $("erro-ativo").textContent = "";
  try {
    await req("POST", "/ativos", { patrimonio: $("patrimonio").value, tipo: $("tipo-ativo").value, descricao: $("descricao-ativo").value, setor: $("setor-ativo").value });
    e.target.reset(); await carregar(); renderAtivos();
  } catch (err) { $("erro-ativo").textContent = err.message; }
});

function renderGuia() {
  const guia = GUIAS[$("guia").value];
  $("passos-guia").innerHTML = guia.passos.map((p, i) => `<label class="passo"><input type="checkbox" value="${i}"><span>${esc(p)}</span></label>`).join("");
}
$("guia").addEventListener("change", renderGuia);
$("usar-guia").addEventListener("click", () => {
  const guia = GUIAS[$("guia").value], verificadas = [...$("passos-guia").querySelectorAll("input:checked")].map((c) => guia.passos[Number(c.value)]);
  $("titulo").value = guia.titulo;
  $("descricao").value = `Problema: ${guia.titulo}.\n\nVerificações realizadas:\n${verificadas.length ? verificadas.map((p) => `- ${p}`).join("\n") : "- Ainda não realizei as verificações sugeridas."}\n\nResultado / mensagem de erro: `;
  $("origem-guia").textContent = "Chamado preparado pelo guia rápido. Revise e complete a descrição antes de enviar.";
  $("origem-guia").hidden = false; $("novo").scrollIntoView({ behavior: "smooth", block: "center" }); $("descricao").focus();
});
renderGuia();

function renderDuvidas() {
  const termo = $("busca-duvida").value.trim().toLocaleLowerCase("pt-BR");
  const resultados = DUVIDAS.filter((d) => `${d.titulo} ${d.tags} ${d.passos.join(" ")}`.toLocaleLowerCase("pt-BR").includes(termo));
  $("lista-duvidas").innerHTML = resultados.map((d, i) => `<article class="duvida"><h3>${esc(d.titulo)}</h3><ol>${d.passos.map((p) => `<li>${esc(p)}</li>`).join("")}</ol><p class="cuidado">${esc(d.cuidado)}</p><button type="button" data-duvida="${DUVIDAS.indexOf(d)}">Ainda preciso de ajuda — preparar chamado</button></article>`).join("") || `<p class="muted">Nenhuma dúvida encontrada. Tente outra palavra ou abra um chamado para a equipe.</p>`;
}
$("busca-duvida").addEventListener("input", renderDuvidas);
$("lista-duvidas").addEventListener("click", (e) => {
  const b = e.target.closest("button[data-duvida]"); if (!b) return;
  const duvida = DUVIDAS[Number(b.dataset.duvida)];
  $("titulo").value = duvida.titulo;
  $("descricao").value = `Problema: ${duvida.titulo}.\n\nVerificações sugeridas:\n${duvida.passos.map((p) => `- ${p}`).join("\n")}\n\nResultado / mensagem de erro: `;
  $("origem-guia").textContent = "Chamado preparado a partir das dúvidas comuns. Revise, descreva o resultado e envie quando estiver pronto.";
  $("origem-guia").hidden = false; $("novo").scrollIntoView({ behavior: "smooth", block: "center" }); $("descricao").focus();
});
renderDuvidas();

$("tela-login").addEventListener("submit", async (e) => {
  e.preventDefault();
  $("erro-login").textContent = "";
  try {
    const r = await req("POST", "/auth/login", { email: $("email").value, senha: $("senha").value });
    guardarToken(r.access_token); $("senha").value = "";
    mostrar(true); ajustarAcesso(); await carregar();
  } catch (err) { $("erro-login").textContent = err.message; }
});

$("sair").addEventListener("click", sair);
$("abrir-recuperacao").addEventListener("click", () => {
  $("email-recuperacao").value = $("email").value;
  $("mensagem-recuperacao").textContent = ""; $("etapa-codigo").hidden = true;
  $("tela-login").hidden = true; $("form-recuperacao").hidden = false; $("email-recuperacao").focus();
});
$("voltar-login").addEventListener("click", () => { $("form-recuperacao").reset(); $("form-recuperacao").hidden = true; $("tela-login").hidden = false; });
$("form-recuperacao").addEventListener("submit", async (e) => {
  e.preventDefault(); $("mensagem-recuperacao").textContent = "";
  try {
    await req("POST", "/auth/recuperar-senha", { email: $("email-recuperacao").value });
    $("etapa-codigo").hidden = false;
    $("mensagem-recuperacao").textContent = "Se o e-mail estiver cadastrado, o código chegará em alguns instantes. Confira também o spam.";
    $("codigo-recuperacao").focus();
  } catch (err) { $("mensagem-recuperacao").textContent = err.message; }
});
$("salvar-recuperacao").addEventListener("click", async () => {
  const nova = $("senha-recuperada").value;
  if (nova !== $("confirma-recuperada").value) { $("mensagem-recuperacao").textContent = "A confirmação não corresponde à nova senha."; return; }
  if (!/[A-Za-z]/.test(nova) || !/\d/.test(nova)) { $("mensagem-recuperacao").textContent = "A nova senha precisa incluir letras e números."; return; }
  try {
    await req("POST", "/auth/redefinir-senha", { email: $("email-recuperacao").value, codigo: $("codigo-recuperacao").value, nova_senha: nova });
    $("form-recuperacao").reset(); $("form-recuperacao").hidden = true; $("tela-login").hidden = false;
    $("email").value = $("email-recuperacao").value; $("mensagem-recuperacao").textContent = "Senha redefinida. Entre com a nova senha.";
    $("senha").focus();
  } catch (err) { $("mensagem-recuperacao").textContent = err.message; }
});
$("abrir-senha").addEventListener("click", () => {
  $("erro-senha").textContent = ""; $("form-senha").hidden = false; $("senha-atual").focus();
});
$("cancelar-senha").addEventListener("click", () => {
  $("form-senha").reset(); $("form-senha").hidden = true; $("erro-senha").textContent = "";
});
$("form-senha").addEventListener("submit", async (e) => {
  e.preventDefault(); $("erro-senha").textContent = "";
  const nova = $("nova-senha").value;
  if (nova !== $("confirma-senha").value) { $("erro-senha").textContent = "A confirmação não corresponde à nova senha."; return; }
  if (!/[A-Za-z]/.test(nova) || !/\d/.test(nova)) { $("erro-senha").textContent = "A nova senha precisa incluir letras e números."; return; }
  try {
    await req("PATCH", "/auth/senha", { senha_atual: $("senha-atual").value, nova_senha: nova });
    $("form-senha").reset(); $("form-senha").hidden = true;
    alert("Senha redefinida com sucesso.");
  } catch (err) { $("erro-senha").textContent = err.message; }
});

if (token) { mostrar(true); carregar().then(ajustarAcesso).catch((e) => { $("erro").textContent = e.message; }); } else { mostrar(false); ajustarAcesso(); }
