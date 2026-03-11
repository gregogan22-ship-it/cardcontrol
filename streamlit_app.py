import streamlit as st
import pandas as pd
import plotly.express as px
from supabase import create_client
from datetime import datetime, timedelta
import json

# ========== НАСТРОЙКИ ==========
st.set_page_config(
    page_title="Карты лояльности", 
    layout="wide",
    page_icon="☕"
)

# Компактный режим для таблиц
st.markdown("""
<style>
    /* Уменьшаем отступы в таблицах */
    .dataframe td, .dataframe th {
        padding: 0.2rem 0.5rem !important;
        font-size: 0.9rem;
    }
    /* Делаем заголовки колонок компактнее */
    .stColumn {
        padding: 0 !important;
    }
</style>
""", unsafe_allow_html=True)

# ========== ПОДКЛЮЧЕНИЕ К SUPABASE ==========
SUPABASE_URL = "https://veedumhehphbbfbcodhy.supabase.co"  # ЗАМЕНИТЕ!
SUPABASE_KEY = "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJpc3MiOiJzdXBhYmFzZSIsInJlZiI6InZlZWR1bWhlaHBoYmJmYmNvZGh5Iiwicm9sZSI6ImFub24iLCJpYXQiOjE3NzI4NjQ2NTksImV4cCI6MjA4ODQ0MDY1OX0.OYUe9Z-ehrher48y0lnpkf_tWI7f9P1Wcd95tFDvdME"                    # ЗАМЕНИТЕ!
TABLE_NAME = "guests"                      # ЗАМЕНИТЕ!
DATE_COLUMN = "created_at"                         # ЗАМЕНИТЕ!
SHOP_COLUMN = "coffee_shop"                # ЗАМЕНИТЕ!

supabase = create_client(SUPABASE_URL, SUPABASE_KEY)

# ========== РАБОТА С ДОЛГОСРОЧНЫМИ ПЛАНАМИ ==========
PLANS_TABLE = "shop_plans"  # Новая таблица

def init_plans_table():
    """Проверяет наличие таблицы планов"""
    try:
        supabase.table(PLANS_TABLE).select("*").limit(1).execute()
        return True
    except:
        st.warning("""
        ⚠️ Таблица для планов не найдена. 
        Создайте её в Supabase SQL Editor:
        
        CREATE TABLE shop_plans (
            id SERIAL PRIMARY KEY,
            shop_address TEXT NOT NULL,
            plan_count INTEGER NOT NULL DEFAULT 0,
            start_date DATE NOT NULL,
            end_date DATE,
            created_at TIMESTAMP DEFAULT NOW(),
            updated_at TIMESTAMP DEFAULT NOW(),
            UNIQUE(shop_address, start_date)
        );
        """)
        return False

def get_plan_for_date(shop_address, target_date):
    """
    Получает план для конкретной кофейни на указанную дату
    Ищет план, который действует на эту дату (start_date <= target_date <= end_date или end_date IS NULL)
    """
    try:
        date_str = target_date.strftime('%Y-%m-%d')
        
        # Ищем план, который действует на указанную дату
        response = supabase.table(PLANS_TABLE)\
            .select("*")\
            .eq("shop_address", shop_address)\
            .lte("start_date", date_str)\
            .or_(f"end_date.is.null,end_date.gte.{date_str}")\
            .order("start_date", desc=True)\
            .limit(1)\
            .execute()
        
        if response.data:
            return response.data[0]['plan_count']
        return 0
    except Exception as e:
        st.error(f"Ошибка загрузки плана: {e}")
        return 0

def get_all_plans_for_date(target_date):
    """
    Получает планы для всех кофеен на указанную дату
    """
    try:
        # Получаем список всех кофеен из основной таблицы
        df = get_data()
        if df.empty:
            return {}
        
        all_shops = df['shop'].unique()
        plans = {}
        
        for shop in all_shops:
            plan = get_plan_for_date(shop, target_date)
            if plan > 0:
                plans[shop] = plan
        
        return plans
    except Exception as e:
        st.error(f"Ошибка загрузки планов: {e}")
        return {}

def save_longterm_plan(shop_address, plan_count, start_date, end_date=None):
    """
    Сохраняет долгосрочный план для кофейни
    """
    try:
        start_date_str = start_date.strftime('%Y-%m-%d')
        end_date_str = end_date.strftime('%Y-%m-%d') if end_date else None
        
        # Проверяем, есть ли уже план с такой датой начала
        existing = supabase.table(PLANS_TABLE)\
            .select("*")\
            .eq("shop_address", shop_address)\
            .eq("start_date", start_date_str)\
            .execute()
        
        data = {
            "shop_address": shop_address,
            "plan_count": plan_count,
            "start_date": start_date_str,
            "end_date": end_date_str,
            "updated_at": datetime.now().isoformat()
        }
        
        if existing.data:
            # Обновляем существующий
            supabase.table(PLANS_TABLE)\
                .update(data)\
                .eq("id", existing.data[0]['id'])\
                .execute()
        else:
            # Создаем новый
            data["created_at"] = datetime.now().isoformat()
            supabase.table(PLANS_TABLE)\
                .insert(data)\
                .execute()
        
        return True
    except Exception as e:
        st.error(f"Ошибка сохранения плана: {e}")
        return False

def get_plan_history(shop_address):
    """
    Получает историю изменений планов для кофейни
    """
    try:
        response = supabase.table(PLANS_TABLE)\
            .select("*")\
            .eq("shop_address", shop_address)\
            .order("start_date", desc=True)\
            .execute()
        return response.data if response.data else []
    except Exception as e:
        st.error(f"Ошибка загрузки истории: {e}")
        return []

def get_current_plan(shop_address):
    """
    Получает текущий действующий план (самый новый с start_date <= сегодня)
    """
    return get_plan_for_date(shop_address, datetime.now().date())

# ========== ЗАГРУЗКА ДАННЫХ ==========
@st.cache_data(ttl=10)  # Обновление каждые 10 секунд
def get_data():
    """Получает данные из Supabase"""
    try:
        response = supabase.table(TABLE_NAME).select(
            f"{DATE_COLUMN}, {SHOP_COLUMN}"
        ).execute()
        
        if not response.data:
            return pd.DataFrame(columns=['date', 'shop'])
        
        df = pd.DataFrame(response.data)
        df = df.rename(columns={
            DATE_COLUMN: 'date', 
            SHOP_COLUMN: 'shop'
        })
        df['date'] = pd.to_datetime(df['date']).dt.date
        return df
    except Exception as e:
        st.error(f"Ошибка загрузки данных: {e}")
        return pd.DataFrame(columns=['date', 'shop'])

# ========== ОСНОВНОЙ ИНТЕРФЕЙС ==========
st.title("☕ Управление выдачей карт лояльности")
st.markdown("### Дашборд с плановыми показателями")

# Сайдбар для навигации
st.sidebar.header("Навигация")
page = st.sidebar.radio(
    "Выберите раздел:",
    ["📊 Дашборд", "📝 Редактирование планов", "⚙️ Настройки"]
)

# Выбор даты
selected_date = st.sidebar.date_input(
    "Выберите дату:",
    value=datetime.now().date()
)

# ========== СТРАНИЦА ДАШБОРДА ==========
if page == "📊 Дашборд":
    # Загружаем данные
    df = get_data()
    plans = get_all_plans_for_date(selected_date)
    
    # Фильтруем по выбранной дате
    df_day = df[df['date'] == selected_date] if not df.empty else pd.DataFrame()
    
    # Статистика за день
    st.subheader(f"📅 Статистика за {selected_date.strftime('%d.%m.%Y')}")
    
    col1, col2, col3, col4 = st.columns(4)
    
    with col1:
        total_day = len(df_day)
        st.metric("Всего выдано за день", total_day)
    
    with col2:
        total_plan = sum(plans.values())
        st.metric("План на день", total_plan)
    
    with col3:
        if total_plan > 0:
            percent = (total_day / total_plan) * 100
            st.metric("Выполнение плана", f"{percent:.1f}%")
        else:
            st.metric("Выполнение плана", "0%")
    
    with col4:
        shops_day = df_day['shop'].nunique() if not df_day.empty else 0
        st.metric("Активных кофеен", shops_day)
    
    # Таблица с детализацией по кофейням
    st.subheader("📋 Детализация по кофейням")
    
    if not df.empty:
        # Получаем ВСЕ уникальные кофейни из общей базы (не только за выбранный день)
        all_shops = df['shop'].unique()
        
        # Создаем словарь с короткими названиями кофеен
        shop_names = {
            # Адрес в базе данных -> Короткое название для отчета
        'ул. Киевская 189 (ТЦ "Южная Галерея")': 'Ашан',
        'ул. Пушкина 4 (На пересечении ул. Карла Маркса и ул. Пушкина': 'Эссе',
        'ул. Пушкина 8 (напротив кинотеатра "Спартак")': 'Кофеин',
        'Ул. Кирова 7': 'Адидас',
        'ул. Кирова 43 (Возле женской консультации и Следственного комитета)': 'Аптека',
        'ул. Кирова 16 (Напротив парка им. К.А. Тренева)': 'Тренева',
        'Ул. Кирова 19, ТРЦ "ЦУМ"': 'ЦУМ',
        'ул. Карла Маркса 7 (Возле магазина "Летуаль" и аптеки "Ригла")': 'КМ',
        'ул. Кирова 30/2 (напротив площади В.И.Ленина)': 'Ленина',
        'ул. Пушкина 10 (магазин "Кипарис" С правой стороны)': 'Кипарис 1',
        'ул. Пушкина 10 (магазин "Кипарис", С Левой стороны)': 'Кипарис 2'
        # Добавьте свои соответствия
    }
    
    # Функция для получения короткого названия
        def get_short_name(shop_address):
            return shop_names.get(shop_address, shop_address)  # Если нет в словаре, показываем адрес
        
        # Собираем статистику для ВСЕХ кофеен
        stats_data = []
        for shop in all_shops:
            # Сколько выдано в выбранный день
            fact = len(df_day[df_day['shop'] == shop]) if not df_day.empty else 0
            
            # План на этот день
            plan = plans.get(shop, 0)
            
            # Короткое название
            short_name = get_short_name(shop)
            
            stats_data.append({
                'shop': shop,
                'short_name': short_name,
                'fact': fact,
                'plan': plan,
                'отклонение': fact - plan,
                '% выполнения': (fact / plan * 100) if plan > 0 else 0
            })
        
        # Создаем DataFrame
        day_stats = pd.DataFrame(stats_data)
        
        # Форматируем процент
        day_stats['% выполнения'] = day_stats['% выполнения'].round(1).map(lambda x: f"{x:.1f}%")
        
        # Сортируем по факту (чтобы кофейни с выдачами были сверху)
        day_stats = day_stats.sort_values('fact', ascending=False)
        
        # Выбираем колонки для отображения
        display_stats = day_stats[['short_name', 'fact', 'plan', 'отклонение', '% выполнения']].copy()
        display_stats = display_stats.rename(columns={
            'short_name': 'Кофейня',
            'fact': 'Факт',
            'plan': 'План',
            'отклонение': 'Отклонение',
            '% выполнения': '% выполнения'
        })
        
        # Функция для подсветки строк
        def highlight_rows(row):
            # Проверяем отклонение (нужно получить его из исходных данных)
            dev = day_stats.loc[row.name, 'отклонение']
            color = '#e6ffe6' if dev >= 0 else '#ffe6e6'
            return [f'background-color: {color}'] * len(row)
        
        # Применяем стили
        styled_df = display_stats.style.apply(highlight_rows, axis=1)
        
        # Отображаем с настроенной шириной колонок
        st.dataframe(
            styled_df,
            use_container_width=True,
            height=400,
            column_config={
                "Кофейня": st.column_config.TextColumn(
                    "🏪 Кофейня",
                    width="medium",
                    help="Название кофейни"
                ),
                "Факт": st.column_config.NumberColumn(
                    "📊 Факт",
                    width=70,
                    help="Фактическое количество выданных карт",
                    format="%d"
                ),
                "План": st.column_config.NumberColumn(
                    "🎯 План",
                    width=70,
                    help="Плановое количество",
                    format="%d"
                ),
                "Отклонение": st.column_config.NumberColumn(
                    "📈 Откл",
                    width=70,
                    help="Отклонение от плана",
                    format="%+d"
                ),
                "% выполнения": st.column_config.TextColumn(
                    "✅ %",
                    width=70,
                    help="Процент выполнения плана"
                )
            }
        )
        
        # Добавляем итоговую строку
        st.markdown("---")
        
        # Создаем колонки для итогов
        total_cols = st.columns([3, 1, 1, 1, 1])
        
        with total_cols[0]:
            st.markdown("**ИТОГО:**")
        with total_cols[1]:
            st.markdown(f"**{day_stats['fact'].sum()}**")
        with total_cols[2]:
            st.markdown(f"**{day_stats['plan'].sum()}**")
        with total_cols[3]:
            total_dev = day_stats['fact'].sum() - day_stats['plan'].sum()
            color = "green" if total_dev >= 0 else "red"
            st.markdown(f"**<span style='color: {color}'>{total_dev:+d}</span>**", unsafe_allow_html=True)
        with total_cols[4]:
            total_percent = (day_stats['fact'].sum() / day_stats['plan'].sum() * 100) if day_stats['plan'].sum() > 0 else 0
            st.markdown(f"**{total_percent:.1f}%**")
        
        # Добавляем информацию о том, что показаны все кофейни
        st.caption(f"📌 Показаны все {len(all_shops)} кофеен. Кофейни с 0 выдач также отображаются.")
        
        # Общая динамика
        st.subheader("📈 Динамика за последние 7 дней")
        
        # Данные за последние 7 дней
        last_week = df[df['date'] >= (selected_date - timedelta(days=7))]
        weekly_stats = last_week.groupby('date').size().reset_index(name='count')
        weekly_stats['date'] = pd.to_datetime(weekly_stats['date'])
        
        fig_trend = px.line(
            weekly_stats, 
            x='date', 
            y='count',
            title="Динамика выдач",
            markers=True
        )
        fig_trend.update_layout(xaxis_title="Дата", yaxis_title="Количество карт")
        st.plotly_chart(fig_trend, use_container_width=True)
        
    else:
        st.info("Нет данных за выбранный период")

# ========== СТРАНИЦА РЕДАКТИРОВАНИЯ ПЛАНОВ ==========
elif page == "📝 Редактирование планов":
    st.subheader("📝 Управление долгосрочными планами")
    
    # Выбор режима
    plan_mode = st.radio(
        "Режим просмотра:",
        ["📅 На конкретную дату", "📊 История планов", "✏️ Редактировать план"],
        horizontal=True
    )
    
    if plan_mode == "📅 На конкретную дату":
        # Просмотр планов на выбранную дату
        view_date = st.date_input(
            "Показать планы на дату:",
            value=selected_date
        )
        
        df = get_data()
        if not df.empty:
            all_shops = sorted(df['shop'].unique())
            
            # Создаем таблицу с планами на выбранную дату
            plan_data = []
            for shop in all_shops:
                plan = get_plan_for_date(shop, view_date)
                plan_data.append({
                    "Кофейня": shop,
                    "План": plan,
                    "Действует с": "Найден" if plan > 0 else "Нет плана"
                })
            
            plan_df = pd.DataFrame(plan_data)
            st.dataframe(plan_df, use_container_width=True)
            
            # Показываем статистику
            total_plan = sum(p['План'] for p in plan_data)
            shops_with_plan = sum(1 for p in plan_data if p['План'] > 0)
            
            col1, col2, col3 = st.columns(3)
            col1.metric("Всего кофеен", len(all_shops))
            col2.metric("Кофеен с планом", shops_with_plan)
            col3.metric("Общий план на день", total_plan)
    
    elif plan_mode == "📊 История планов":
        # Просмотр истории изменений для выбранной кофейни
        df = get_data()
        if not df.empty:
            all_shops = sorted(df['shop'].unique())
            selected_shop = st.selectbox("Выберите кофейню:", all_shops)
            
            history = get_plan_history(selected_shop)
            
            if history:
                # Форматируем историю для отображения
                history_data = []
                for plan in history:
                    end_date = plan['end_date'] if plan['end_date'] else "бессрочно"
                    history_data.append({
                        "Дата начала": plan['start_date'],
                        "Дата окончания": end_date,
                        "План": plan['plan_count'],
                        "Создан": plan['created_at'][:10] if 'created_at' in plan else "неизвестно"
                    })
                
                hist_df = pd.DataFrame(history_data)
                st.dataframe(hist_df, use_container_width=True)
                
                # Визуализация истории планов
                if len(history) > 1:
                    fig = px.line(
                        pd.DataFrame(history_data),
                        x='Дата начала',
                        y='План',
                        title=f"История изменения планов для {selected_shop}",
                        markers=True
                    )
                    st.plotly_chart(fig, use_container_width=True)
            else:
                st.info(f"Нет истории планов для {selected_shop}")
    
    else:  # Режим редактирования
        st.subheader(f"✏️ Редактирование долгосрочного плана")
        
        df = get_data()
        if not df.empty:
            all_shops = sorted(df['shop'].unique())
            
            with st.form("longterm_plan_form"):
                col1, col2 = st.columns(2)
                
                with col1:
                    selected_shop = st.selectbox(
                        "Выберите кофейню:",
                        all_shops,
                        key="plan_shop"
                    )
                    
                    plan_value = st.number_input(
                        "План на день:",
                        min_value=0,
                        max_value=1000,
                        value=0,
                        step=1,
                        key="plan_value"
                    )
                
                with col2:
                    start_date = st.date_input(
                        "Дата начала действия плана:",
                        value=datetime(2026, 1, 1),  # Начало года
                        key="start_date"
                    )
                    
                    end_date = st.date_input(
                        "Дата окончания (оставьте пустым для бессрочного):",
                        value=None,
                        key="end_date"
                    )
                
                # Показываем текущий план
                current_plan = get_plan_for_date(selected_shop, start_date)
                if current_plan > 0:
                    st.info(f"Текущий план на {start_date.strftime('%d.%m.%Y')}: {current_plan}")
                
                col1, col2, col3 = st.columns(3)
                with col1:
                    submitted = st.form_submit_button("💾 Сохранить план")
                with col2:
                    set_for_year = st.form_submit_button("📅 На весь 2026 год")
                with col3:
                    clear_plan = st.form_submit_button("🗑️ Удалить план")
                
                if submitted:
                    end = end_date if end_date else None
                    if save_longterm_plan(selected_shop, plan_value, start_date, end):
                        st.success(f"✅ План сохранен для {selected_shop} с {start_date.strftime('%d.%m.%Y')}")
                        st.balloons()
                
                if set_for_year:
                    # Устанавливаем план на весь год
                    year_end = datetime(2026, 12, 31)
                    if save_longterm_plan(selected_shop, plan_value, start_date, year_end):
                        st.success(f"✅ План установлен на период с {start_date.strftime('%d.%m.%Y')} до 31.12.2026")
                
                if clear_plan:
                    # Удаляем план (устанавливаем 0)
                    if save_longterm_plan(selected_shop, 0, start_date):
                        st.success(f"✅ План удален для {selected_shop}")

# ========== СТРАНИЦА НАСТРОЕК ==========
elif page == "⚙️ Настройки":
    st.subheader("⚙️ Настройки подключения")
    
    with st.expander("🔧 Настройки Supabase", expanded=True):
        st.info("""
        Эти настройки нужно изменить в коде программы:
        
        **SUPABASE_URL** = "https://ваш-проект.supabase.co"
        **SUPABASE_KEY** = "ваш-anon-ключ"
        **TABLE_NAME** = "название_таблицы"
        **DATE_COLUMN** = "created_at"
        **SHOP_COLUMN** = "coffee_shop_address"
        """)
    
    with st.expander("📊 О программе"):
        st.markdown("""
        **Дашборд управления картами лояльности**
        
        **Функционал:**
        - Просмотр выдач по дням и кофейням
        - Установка плановых показателей
        - Анализ выполнения плана
        - Автоматическое обновление данных
        
        **Технологии:**
        - Streamlit
        - Supabase
        - Pandas
        - Plotly
        """)
    
    with st.expander("🆘 Помощь"):
        st.markdown("""
        **Как пользоваться:**
        
        1. Выберите дату в боковом меню
        2. На вкладке "Дашборд" смотрите статистику
        3. На вкладке "Редактирование планов" устанавливайте планы
        4. Данные обновляются автоматически каждые 10 секунд
        
        **Горячие клавиши:**
        - R - обновить данные
        - Ctrl+F - поиск по таблице
        """)

# Нижний колонтитул
st.markdown("---")
col1, col2, col3 = st.columns(3)
with col1:
    st.caption(f"🔄 Данные обновлены: {datetime.now().strftime('%H:%M:%S')}")
with col2:
    st.caption(f"📅 Выбрана дата: {selected_date.strftime('%d.%m.%Y')}")
with col3:
    st.caption("☕ Карты лояльности v2.0")