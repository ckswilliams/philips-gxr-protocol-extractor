# -*- coding: utf-8 -*-
"""
Created on Fri Jan 12 15:55:32 2024

@author: chris williams

This script processes the evaviewdata and evagendata into a cohesive and readable spreadsheet for review.

Adjust the names of the files in the 'initial load' section, then run the whole script.

You need a 'genset' file and a 'view' file, and optionally a 'previously reviewed genset' file.
These files can be obtained from the Philips protocol database by following the instructions in the readme file. 

It will produce an Excel workbook with a sheet for each generation set, and an index sheet linking to each generation set and summarising the results of the automatic checks and whether any similar sets were identified.

The 'reviewed_gen_fn' should point to a genset that you have previously reviewed and found to be acceptable, or one from another system - it will then allow you to highlight
any protocols which have changed from 'reviewed' file.

"""

#%%

import pandas as pd


#%% 

gen_fn = '/path/to/evagendata.csv'
view_fn = '/path/to//evaviewdata.csv'
#reviewed_gen_fn = '/path/to/previous_gensets.xlsx'
reviewed_gen_fn = None

output_excel_name = '/path/to/outputdirectory/protocoloutput.xlsx'
#%% initial load

def load_file(fn):
    if fn[-4:] == '.csv':
        df = pd.read_csv(fn)
        df = df.iloc[1:-1,:]
        return df
    elif fn[-5:] == '.xlsx':
        return pd.read_excel(fn)

df = load_file(gen_fn)
    
view_df = load_file(view_fn)
if reviewed_gen_fn is not None:
    reviewed_gen_df = load_file(reviewed_gen_fn)
else:
    reviewed_gen_df = pd.DataFrame(columns=['genSetName', 'genSetID', 'PTCType', 'kV', 'mAs', 'mA', 'ms', 'Filter',
           'Focus', 'AEC', 'Grid', 'PTC', 'EI_T'])

#%% basic data processing

focus_map = {0:"Fine",1:"Medium",2:"Large"}
grid_map = {0:"Gridless",2:"Grid", 1:"Grid optional"}
AEC_map = {0:"No",1:"Yes"}
filter_map = {0:'None',2:'0.1 mmCu+1 mmAl'}
ptc_categories = ['Newborn','Baby','Child','Small','Normal','Large','Extra large']
ptc_map = {k:v for k,v in enumerate(ptc_categories)}

def process_df(df):
    
    numeric_cols = ['mAs', 'mA','ms','kV','Focus','PTCType','Grid', 'AEC', 'Filter']
    for col in numeric_cols:
        df[col] = pd.to_numeric(df[col])
    
    df.mAs = df.mAs/10
    df.mA = df.mA/10
    df.ms = df.ms/10
    
    if 'SupportedExpoGrid' in df.columns:
        df = df.rename(columns={'SupportedExpoGrid':'Grid'})
    if 'ExpoAECMode' in df.columns:
        df = df.rename(columns={'ExpoAECMode':'AEC'})
    
    df.AEC = df.AEC.map(AEC_map)
    df.Focus = df.Focus.map(focus_map)
    df.Grid = df.Grid.map(grid_map)
    df.Filter = df.Filter.map(filter_map)
    df['PTC'] = df.PTCType.map(ptc_map)
    return df

#%%
df = process_df(df)
reviewed_gen_df = process_df(reviewed_gen_df)

#%% there are some cases where a gen set shares a name with another gen set... 

mark = (df.groupby('genSetName').genSetID.unique().str.len() > 1).loc[lambda x: x]
df.loc[df.genSetName.isin(mark.index),'genSetName'] = df.loc[df.genSetName.isin(mark.index),'genSetName']+df.loc[df.genSetName.isin(mark.index),'genSetID'].astype(str)
view_df.loc[view_df.genSetName.isin(mark.index),'genSetName'] = view_df.loc[view_df.genSetName.isin(mark.index),'genSetName']+view_df.loc[view_df.genSetName.isin(mark.index),'genSetID'].astype(str)

#%% as above, separate duplicate gen set names in the 'previously reviewed' data
mark = (reviewed_gen_df.groupby('genSetName').genSetID.unique().str.len() > 1).loc[lambda x: x]
reviewed_gen_df.loc[reviewed_gen_df.genSetName.isin(mark.index),'genSetName'] = reviewed_gen_df.loc[reviewed_gen_df.genSetName.isin(mark.index),'genSetName']+reviewed_gen_df.loc[reviewed_gen_df.genSetName.isin(mark.index),'genSetID'].astype(str)
#view_reviewed_gen_df.loc[view_reviewed_gen_df.genSetName.isin(mark.index),'genSetName'] = view_reviewed_gen_df.loc[view_reviewed_gen_df.genSetName.isin(mark.index),'genSetName']+view_reviewed_gen_df.loc[view_reviewed_gen_df.genSetName.isin(mark.index),'genSetID'].astype(str)

#%% skip any of the unused anatomical regions to save time

skip_regions = ['Specimen Study',
#'GI Studies',
'SERVICE',
'Non Use']
view_df = view_df.loc[lambda x: ~x.anatomical_region.isin(skip_regions)]
df = df.loc[df.genSetName.isin(view_df.genSetName)]

#%% get all gen set names

df = df.loc[~df.genSetName.isna()]
gen_sets = df.genSetName.sort_values().unique()


#%% look for duplicate gen sets

comp_cols = 'kV','mAs','mA','ms','Filter','Focus','AEC','Grid','PTC'

output = []

for gen_set in gen_sets:
    gen_set_df = df.loc[lambda x: x.genSetName == gen_set].reset_index()
    
    first_instance_of_genset = True
    for comp_gen_set in gen_sets:
        if gen_set == comp_gen_set:
            first_instance_of_genset=False
            continue
        comp_set_df = df.loc[lambda x: x.genSetName == comp_gen_set].reset_index(drop=True)
        comp_result = {'gen_set_id':gen_set_df.genSetID.iloc[0],
                       'comp_set_id':comp_set_df.genSetID.iloc[0],
                       'gen_set':gen_set,
                       'comp_set':comp_gen_set,
                       'first_instance':first_instance_of_genset}
        comp = gen_set_df.loc[:,comp_cols].reset_index(drop=True) == comp_set_df.loc[:,comp_cols]
        ptc_comp = comp.all(axis=1)
        #if ptc_comp.any():
        
        comp_result['match_level'] = 0
        comp_result['match_details'] = {}
        for i in ptc_comp.index:
            if ptc_comp[i]:
                comp_result['match_details'][i] = True
                comp_result['match_level'] += 1
            else:
                comp_result['match_details'][i] = False
        comp_result['ALL'] = ptc_comp.all()
    #if len(comp_result) > 0:
        output.append(comp_result)
dup_det_df = pd.DataFrame(output)

#%% look for sets that exactly matched previously reviewed sets:

comp_cols = 'kV','mAs','mA','ms','Filter','Focus','AEC','Grid','PTC'
reviewed_gen_sets = reviewed_gen_df.genSetName.unique()

output = []

for gen_set in gen_sets:
    gen_set_df = df.loc[lambda x: x.genSetName == gen_set].reset_index()
    
    first_instance_of_genset = True
    for comp_gen_set in reviewed_gen_sets:

        comp_set_df = reviewed_gen_df.loc[lambda x: x.genSetName == comp_gen_set].reset_index()
        comp_result = {'gen_set_id':gen_set_df.genSetID.iloc[0],
                       'comp_set_id':comp_set_df.genSetID.iloc[0],
                       'gen_set':gen_set,
                       'comp_set':comp_gen_set,
                       'first_instance':first_instance_of_genset}
        comp = gen_set_df.loc[:,comp_cols] == comp_set_df.loc[:,comp_cols]
        ptc_comp = comp.all(axis=1)
        #if ptc_comp.any():
        
        comp_result['match_level'] = 0
        comp_result['match_details'] = {}
        for i in ptc_comp.index:
            if ptc_comp[i]:
                comp_result['match_details'][i] = True
                comp_result['match_level'] += 1
            else:
                comp_result['match_details'][i] = False
        comp_result['ALL'] = ptc_comp.all()
    #if len(comp_result) > 0:
        output.append(comp_result)
if len(output)> 0:
    reviewed_det_df = pd.DataFrame(output)
else:
    reviewed_det_df = pd.DataFrame(columns=['gen_set_id', 'comp_set_id', 'gen_set', 'comp_set', 'first_instance',
           'match_level', 'match_details', 'ALL'])




#%% produce the workbook
writer = pd.ExcelWriter(output_excel_name, engine='xlsxwriter')
workbook = writer.book
cell_format_link = workbook.add_format()
cell_format_link.set_underline(1)
cell_format_link.set_font_color('blue')

cell_format_purp = workbook.add_format()
cell_format_purp.set_bg_color('purple')

cell_format_orange = workbook.add_format()
cell_format_orange.set_bg_color('orange')


index_sheet = writer.book.add_worksheet('Index')
index_sheet.write(0,0, 'X-Ray Protocol Review Sheet')
index_sheet.write(2,0, 'Physics reviewing')
index_sheet.write(3,0, 'Technologist reviewing')
index_sheet.write(1,2, 'Review date')
index_sheet.write(1,1, 'Name')
index_sheet.write(1,3, 'Contact')
index_sheet.write(6,0, 'Please sign off with OK or Not OK')

index_sheet.write(0,5, 'Philips Protocol extraction/review')
index_sheet.write(1,5, 'Use notes:')
index_sheet.write(2,5, 'The automatic issue detection is a blunt tool, and many')
index_sheet.write(3,5, 'cases fail these tests that are reasonable')
index_sheet.write(3,6, 'Duplicated or previously reviewed cases can reasonably be skipped ')


index_sheet.write(8,0,'Sheet Name')
index_sheet.write(8,1,'Generation Set Name')
index_sheet.write(8,2,'Auto check status')
index_sheet.write(8,3,'Physics signoff')
index_sheet.write(8,4,'Tech signoff')
index_sheet.write(8,5,'Comment - any details about an issue that was identified with the set')
index_sheet.write(8,6,'Duplicated')
index_sheet.write(8,7,'Already reviewed?')


current_row = 9


for i, gen_set in enumerate(gen_sets):

    sheet_name = f's{str(i).zfill(2)}'
#    things = ['examination_type','view_type','anatomical_region']
    
    index_sheet.write(current_row,1, f'=HYPERLINK("#{sheet_name}!A1","{sheet_name}")',cell_format_link)
    index_sheet.write(current_row,0,f"={sheet_name}!B1") # gen set name
    index_sheet.write(current_row,2,f"={sheet_name}!E1") # 
    index_sheet.write(current_row,3,f"={sheet_name}!B2") # 
    index_sheet.write(current_row,4,f"={sheet_name}!B3") # 
    index_sheet.write(current_row,5,f"={sheet_name}!B4") # 
    #index_sheet.write(current_row,6,f"={sheet_name}!B4") %todo fix


    
    gen_set_df = df.copy().loc[lambda x: x.genSetName==gen_set]
#    for thing in things:
#        gen_set_df = gen_set_df.loc[lambda x: x[thing] == x[thing].iloc[0]]
    
    gen_set_df = gen_set_df.loc[:,'kV':]
    gen_set_df = gen_set_df.loc[:,['PTC']+[col for col in gen_set_df.columns if col !='PTC']]
    gen_set_df = gen_set_df.reset_index(drop=True)
    
    view_set_df = view_df.loc[lambda x: (x.genSetName==gen_set),:'ProcName']
    
    view_set_df['physics OK']=''
    view_set_df['tech OK']=''
    gen_set_df['power metric']=(gen_set_df.kV**2*gen_set_df.mAs/1000).round(1)
    gen_set_df['msxmA'] = gen_set_df.ms*gen_set_df.mA/1000
    gen_set_df['setting_issue'] = (gen_set_df.mAs/(gen_set_df.mA*gen_set_df.ms/1000)-1).abs()>0.1
    gen_set_df['AEC_target_issue'] = (
        (gen_set_df.AEC == "Yes") & (gen_set_df.shift(-1).AEC == "Yes") & 
        (gen_set_df.Grid=="Gridless") & (gen_set_df.shift(-1).Grid !="Gridless") & 
        (gen_set_df.EI_T >= gen_set_df.shift(-1).EI_T)
        )
    
    
    
    gen_set_df.to_excel(writer, sheet_name=sheet_name, startrow=5, index=False)
    view_set_df.to_excel(writer, sheet_name=sheet_name, startrow=16, index=False)
    
    col_start_row = 16
    charts = {
        'kV':{'x_col':'A', 'y_col':'B','chart_pos':f'G{col_start_row}', 'max_val':gen_set_df.kV.max()},
        'mAs':{'x_col':'A', 'y_col':'C','chart_pos':f'G{col_start_row+15}', 'max_val':gen_set_df.mAs.max()},
        'Output metric':{'x_col':'A', 'y_col':'K','chart_pos':f'G{col_start_row+30}', 'max_val':gen_set_df['power metric'].max()},
        'mAs in ms/mA mode':{'x_col':'A', 'y_col':'L','chart_pos':f'K{col_start_row+15}', 'max_val':gen_set_df['msxmA'].max()},
        }
    
    def add_chart(writer, sheet_name, chart_position, y_col, x_col='A', chart_title=None,
                  row_start=8, row_finish=14, aec_threshold=None, grid_threshold=None,
                  filter_threshold= None, max_val=None):
        workbook = writer.book
        chart = workbook.add_chart({'type': 'scatter'})
        chart.set_title({'name':chart_title})
        worksheet = writer.sheets[sheet_name]
        
        chart.add_series({'categories':f'={sheet_name}!{make_range(x_col,row_start, row_finish)}',
                          'values': f'={sheet_name}!{make_range(y_col, row_start, row_finish)}',
                          'name':chart_title,
                          #'line': {'none': True},
                          #'marker': {'type': 'automatic'}
                          })
        
        
        def extra_description_set(chart, options, cutoff, value, name, no_name=None):
    
            if no_name is None:
                no_name = 'No '+name
            cats = [str(i) for i in range(1,cutoff+1)]
            vals = [str(value) for i in cats]
            extra_description_series(chart, cats, vals, no_name)
            
            cats = [str(i) for i in range(cutoff+1, len(options)+1)]
            vals = [str(value) for i in cats]
            extra_description_series(chart, cats, vals, name)
        
    
        def extra_description_series(chart, cats, vals, name):
            chart.add_series({#'categories':'={"'+'","'.join(ptc_categories[:i])+'"}',
                              'categories':'={'+','.join(cats)+'}',
                              'values':'={'+','.join(vals)+'}',
                             'name':name,
                             'marker':{'type':'square', 'size':3},
                             'line': {'none':False, 'width':4},
                             })
            
            
        if aec_threshold is not None:
            for i, c in enumerate(ptc_categories):
                if aec_threshold==c:
                    break
            if aec_threshold == 'none':
                i=i+1
            extra_description_set(chart, ptc_categories, i, 0, 'AEC')
            
    
        
        if grid_threshold is not None:
            for i, c in enumerate(ptc_categories):
                if grid_threshold==c:
                    break
            if grid_threshold == 'none':
                i=i+1
            if max_val is None:
                val = -3
            else:
                val = -max_val/25
            extra_description_set(chart, ptc_categories, i, val, 'Grid')
        
        if filter_threshold is not None:
            for i, c in enumerate(ptc_categories):
                if filter_threshold==c:
                    break
            if filter_threshold == 'none':
                i=i+1
            if max_val is None:
                val = -6
            else:
                val = -max_val/12.5
            extra_description_set(chart, ptc_categories, i, val, 'No Filter', '0.1 mmCu+1 mmAl')
        
        
        worksheet.insert_chart(chart_position, chart)
        
        
        
    def make_range(col, start, finish):
        return f'${col}${start}:${col}${finish}'
        
    
    aecthrsh = gen_set_df.loc[lambda x: x.AEC=='Yes', 'PTC']
    if aecthrsh.shape[0] > 0:
        aecthrsh = aecthrsh.iloc[0]
    else:
        aecthrsh='none'
    grdthrsh = gen_set_df.loc[lambda x: x.Grid=='Grid', 'PTC']
    if grdthrsh.shape[0] > 0:
        grdthrsh=grdthrsh.iloc[0]
    else:
        grdthrsh='none'
    fltthrsh = gen_set_df.loc[lambda x: x.Filter=='None', 'PTC']
    if fltthrsh.shape[0] > 0:
        fltthrsh=fltthrsh.iloc[0]
    else:
        fltthrsh='none'
    
    for label, data in charts.items():
        add_chart(writer,
                  sheet_name,
                  chart_position=data['chart_pos'],
                  y_col=data['y_col'],
                  x_col=data['x_col'],
                  chart_title=label,
                  aec_threshold=aecthrsh,
                  grid_threshold=grdthrsh,
                  filter_threshold=fltthrsh,
                  row_start = 7,
                  row_finish=13,
                  max_val=data['max_val'])
    
    
    worksheet = writer.sheets[sheet_name]
    
    worksheet.write(4,0, 'Generation Set Details')
    worksheet.write(15,0, 'Exams/Views\r\n using this set')
    
    worksheet.write(0,0, 'Generation Set')
    worksheet.write(0,1, gen_set)
    
    worksheet.write(1,0, 'Overall Physics OK')
    worksheet.write(1,1, ' ')
    
    worksheet.write(2,0, 'Overall Tech OK')
    worksheet.write(2,1, ' ')
    
    worksheet.write(3,0, 'Comment')
    worksheet.write(3,1, ' ')
    
    worksheet.write(0,2, f'=HYPERLINK("#Index!A{current_row+1}","INDEX LINK")',cell_format_link)
    
    #automatic checks
    pass_lookup = {True:'Pass', False:'Fail'}
    
    worksheet.write(0,3,'Automatic checks')
    #AEC is ever off at a size larger than when it's first on
    aec_check = not ((gen_set_df.AEC=='Yes').shift(1) & (gen_set_df.AEC=='No')).any()
    worksheet.write(1,3, 'AEC Check')
    worksheet.write(1,4, pass_lookup[aec_check])
    
    # grid is ever off at a ptc larger than when it's first on
    grid_check = not ((gen_set_df.Grid=='Grid').shift(1) & (gen_set_df.Grid=='Gridless')).any()
    worksheet.write(2,3, 'Grid check')
    worksheet.write(2,4, pass_lookup[grid_check])
    
    # Filter is ever on at a ptc larger than when it's first off
    filter_check = not ((gen_set_df.Grid=='None').shift(1) & (gen_set_df.Grid=='0.1 mmCu+1 mmAl')).any()
    worksheet.write(3,6, 'Filter check')
    worksheet.write(3,7, pass_lookup[filter_check])
    
    
    EI_t_check = not gen_set_df.AEC_target_issue.any()
    worksheet.write(4,6, 'EI target check 1')
    worksheet.write(4,7, pass_lookup[EI_t_check])
    
    # overall power, kV, or mAs ever decrease
    # mAs and power are allowed to decrease only if filtration is also turned off at the same time
    kV_test = not (gen_set_df.kV-gen_set_df.kV.shift(1)<0).any()
    mAs_test = not ((gen_set_df.mAs>gen_set_df.mAs.shift(-1)) & (gen_set_df.Filter==gen_set_df.shift(-1).Filter)).any()
    power_test = not ((gen_set_df['power metric']>gen_set_df['power metric'].shift(-1)) & (gen_set_df.Filter==gen_set_df.shift(-1).Filter)).any()
    
    worksheet.write(3,3, 'Technique decr. check')
    worksheet.write(3,4, pass_lookup[kV_test and mAs_test and power_test])
    
    worksheet.write(4,3, 'mAs vs ma/ms check')
    settings_test = not gen_set_df.setting_issue.any()
    worksheet.write(4,4, pass_lookup[settings_test])
    

    
    matching_sets = dup_det_df.loc[lambda x: (x.gen_set == gen_set) & (x.match_level > 4)]
    match_strings = matching_sets.comp_set +' (' + matching_sets.match_level.astype(str)+'/7 match)'
    prior_matches = matching_sets.loc[lambda x: x.first_instance].loc[lambda x: x.match_level > 5]
    
    reviewed_other_sys = reviewed_det_df.loc[lambda x: x.gen_set==gen_set].loc[lambda x: x.match_level==7]
    previously_reviewed = reviewed_other_sys.shape[0]>0
    
    worksheet.write(0,6, 'Other generation sets which closely match this one:')
    if matching_sets.shape[0] > 0:
        worksheet.write(1,6, ','.join(match_strings))
    else:
        worksheet.write(1,6, 'None')
    
    if not all([aec_check, grid_check, kV_test,mAs_test, power_test, EI_t_check]):
        worksheet.write(0,4, 'Failed auto check')
        worksheet.set_tab_color('orange')
    else:
        worksheet.write(0,4, 'Passed auto check')
    
    if prior_matches.shape[0] > 0:
        worksheet.write(1,2, 'DUPLICATE GEN SET')
        index_sheet.write(current_row,6,'Duplicated', cell_format_purp)
        worksheet.set_tab_color('purple')
    else:
        index_sheet.write(current_row,6,' ')
    
    
    if previously_reviewed:
        worksheet.write(2,2, 'DUP ON OTHER SYSTEM')
        index_sheet.write(current_row,7,'Already Reviewed', cell_format_purp)
        worksheet.set_tab_color('purple')
    else:
        index_sheet.write(current_row,7,' ')
    #index_sheet.write(8,7,'Already reviewed?')
    
    worksheet.autofit()
    current_row += 1

    
index_sheet.autofit()
writer.close()


