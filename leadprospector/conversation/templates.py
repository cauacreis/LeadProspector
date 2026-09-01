from leadprospector.database.models import ConversationStage, ChannelType


TEMPLATES = {
    ConversationStage.GREETING: {
        ChannelType.WHATSAPP: [
            "Oi {first_name}! 👋 Tudo bem? Vi que você é {title} na {company} e achei que faria sentido conversar.\n\nO {product_name} ajuda empresas como a sua a {value_props}.\n\nVale a pena um papo rápido de 10 min?",
            "Oi {first_name}! Tudo certo? 😊\n\nEstou entrando em contato porque o {product_name} tem ajudado {title}s de empresas como a {company} a {value_props.split(chr(10))[0].replace('• ', '')}.\n\nFaz sentido conversar brevemente?",
        ],
        ChannelType.EMAIL: [
            "Assunto: {first_name}, vi que você é {title} na {company}\n\nOi {first_name},\n\nTudo bem? Estou entrando em contato porque vi seu perfil e achei que o {product_name} poderia ser relevante para a {company}.\n\nEm resumo: ajudamos {title}s a {value_props.split(chr(10))[0].replace('• ', '')}.\n\nVale a pena uma conversa de 15 min?\n\nAbs,\nEquipe {product_name}",
        ],
    },
    ConversationStage.QUALIFICATION: {
        ChannelType.WHATSAPP: [
            "Legal! Pra eu entender melhor: qual o maior desafio da {company} hoje em relação a [área do produto]?",
            "Entendi! Me conta: como vocês estão resolvendo isso hoje na {company}?",
        ],
        ChannelType.EMAIL: [
            "Obrigado pela resposta, {first_name}!\n\nPra eu personalizar melhor: qual o maior desafio da {company} hoje nessa área?",
        ],
    },
    ConversationStage.DISCOVERY: {
        ChannelType.WHATSAPP: [
            "Faz sentido. E hoje, como é o processo? Vocês usam alguma ferramenta ou é manual?",
            "Entendi. E qual o impacto disso no dia a dia da equipe? Tem gerado gargalo?",
        ],
        ChannelType.EMAIL: [
            "Obrigado por compartilhar!\n\nUma pergunta: hoje esse processo é manual ou vocês usam alguma solução? Qual o principal gargalo?",
        ],
    },
    ConversationStage.VALUE_DEMO: {
        ChannelType.WHATSAPP: [
            "Exatamente por isso que o {product_name} existe! 🎯\n\nNós {value_props}.\n\nQuer que eu mostre um demo rápido de 15 min? Posso agendar pro melhor horário pra você.",
            "O {product_name} resolve isso justamente. Temos clientes no mesmo segmento que {company} e eles viram [resultado].\n\nTopa uma call breve pra eu mostrar na prática?",
        ],
        ChannelType.EMAIL: [
            "Perfeito, {first_name}!\n\nO {product_name} foi feito exatamente pra isso. Alguns resultados de clientes similares:\n{value_props}\n\nQuer agendar um demo de 15 min? Me passa uns 3 horários bons pra você.",
        ],
    },
    ConversationStage.OBJECTION_HANDLING: {
        ChannelType.WHATSAPP: {
            "price": [
                "Entendo o orçamento apertado. 😅\n\nMuitos clientes achavam o mesmo no começo, mas perceberam que o ROI compensa: [caso específico].\n\nTopa ver os números? Se não fizer sentido, sem compromisso.",
                "Faz total sentido. O investimento no {product_name} é a partir de ${low_ticket_price} (plano inicial) ou ${high_ticket_price} (completo).\n\nA maioria recupera em [tempo]. Quer que eu faça a conta pro seu caso?",
            ],
            "time": [
                "Entendo, tempo é ouro. ⏰\n\nA call é só 15 min e eu faço todo o trabalho pesado. Se não valer a pena, você me fala e paramos por aí.\n\nQue tal essa semana?",
                "Sem problemas! Posso mandar um vídeo de 2 min resumindo? Assim você vê no seu tempo.",
            ],
            "competitor": [
                "Ótimo que já olharam outros! 👍\n\nNosso diferencial é [diferencial único]. Clientes que migraram do [concorrente] ganharam [benefício].\n\nQuer comparar lado a lado?",
            ],
            "trust": [
                "Totalmente compreensível. 🤝\n\nTemos cases de empresas como [exemplo] e oferecemos [garantia/trial].\n\nQuer falar com algum cliente de referência?",
            ],
        },
        ChannelType.EMAIL: {
            "price": [
                "Entendo a preocupação com orçamento.\n\nO ROI médio dos nossos clientes é [X]x em [tempo]. Posso fazer uma projeção pro seu caso?\n\nSe não fizer sentido, zero compromisso.",
            ],
        },
    },
    ConversationStage.CLOSING: {
        ChannelType.WHATSAPP: [
            "Perfeito! 🎉\n\nPróximos passos:\n1. Call de 15 min pra alinhar detalhes\n2. Proposta personalizada\n3. Início em [tempo]\n\nMe passa 3 horários bons?",
            "Topa! 👏\n\nVou mandar o link de agendamento: [link]\n\nQualquer dúvida, tô aqui!",
        ],
        ChannelType.EMAIL: [
            "Excelente, {first_name}!\n\nPróximos passos:\n1. Agendar call de onboarding (15 min)\n2. Enviar proposta customizada\n3. Iniciar em até 48h\n\nLink para agendar: [link]\n\nQualquer coisa, responda este email.\n\nAbs,\nEquipe {product_name}",
        ],
    },
}


def get_template(stage: ConversationStage, channel: ChannelType) -> str | None:
    stage_templates = TEMPLATES.get(stage, {})
    channel_templates = stage_templates.get(channel, [])

    if isinstance(channel_templates, dict):
        return channel_templates

    if channel_templates:
        import random
        return random.choice(channel_templates)

    return None


def get_objection_template(objection_type: str, channel: ChannelType) -> str | None:
    objection_templates = TEMPLATES.get(ConversationStage.OBJECTION_HANDLING, {})
    channel_templates = objection_templates.get(channel, {})

    if isinstance(channel_templates, dict):
        templates = channel_templates.get(objection_type, [])
        if templates:
            import random
            return random.choice(templates)

    return None